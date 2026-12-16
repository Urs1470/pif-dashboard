# 2026-11-22 Asistentul în Torqa: registrul, firul de chat și push FCM, în `/api/asistent`

Pagina System din Torqa devine un hub: ce cere atenția lui Ion (registrul asistentului proactiv de pe
laptop-server), un fir de chat cu asistentul (mesajele lui Ion devin taskuri în coada Claude, răspunsurile
vin înapoi în fir) și notificări push native prin FCM. pif-dashboard e doar **depozitul și poșta**: stochează
registrul, acțiunile, firul și tokenurile și trimite push-ul. Nu rulează LLM și nu creează taskuri.
Codul: `blueprints/asistent.py` (rutele), `blueprints/fcm.py` (transportul FCM, doar bibliotecă standard). v1.1 (aditiv: `ref`, `tinta`,
`alegere`, întrebări cu opțiuni, prezența mașinilor): secțiunea „v1.1” mai jos. v1.2 (aditiv: detaliile unui mesaj al asistentului, `are_detalii`): secțiunea „v1.2”. v1.5 (aditiv: `PUT /api/asistent/fir/<id>`, mesajul `lucreaza` se actualizează pe loc, `actualizat`): secțiunea „v1.5”. v1.6 (aditiv: `ref.tip` `task` și `proiect`, `ref_tipuri` în `GET`): secțiunea „v1.6”. v1.7 (aditiv: `pasi` și `durata_s` pe răspuns, butonul Stop, poze și PDF atașate la mesaj, `capabilitati` în `GET`): secțiunea „v1.7”. v1.8 (aditiv: conversația vocală cu Torq intră în același fir, `POST /api/asistent/fir/voce`, `sursa: voce`): secțiunea „v1.8”. v1.9 (aditiv, cu o schimbare de sens la `push`: `rev`, `?dupa=` și `ETag` pe `GET /api/asistent`, fluxul `GET /api/asistent/evenimente`, push-ul trimis din fundal): secțiunea „v1.9”. v1.10 (aditiv: `carduri` pe mesajul `brief`, `POST /api/asistent/fir/<id>/carduri/<card_id>` cu „da” / „nu”, `card` pe răspunsul lui Ion): secțiunea „v1.10”. v1.11 (aditiv: `resurse` în prezența mașinilor, cât de ocupat e fiecare PC, pentru plasarea lucrărilor cozii): secțiunea „v1.11”. v1.13 (aditiv: fișiere în fir în ambele sensuri, adică atașamentele cresc la GIF, xlsx, docx, pptx, md, csv, txt, își păstrează numele, se pot pune și pe mesajul asistentului, iar mesajele primesc `fisiere`): secțiunea „v1.13”. v1.14 (aditiv, cu o coloană nouă în baza firului, schema v50: `loc` pe fiecare mesaj, adică în ce filă din Torqa se arată: `chat`, `lucru`, `activitate`, `sistem`, `idei`; chatul rămâne unul singur): secțiunea „v1.14”. v1.19 (aditiv: audio wav, mp3, ogg, m4a și video mp4, webm în atașamente, cu player în Torqa): secțiunea „v1.19”.

Trei părți vorbesc prin pif-dashboard (fișiere ca `blueprints/sistem.py`, fără tabele, fără migrare):
- **asistentul** de pe laptop-server (`tools/asistent/atentie.py` în Knowledge), cu tokenul de MAȘINĂ;
- **Torqa** (web și Android), cu sesiunea sau tokenul de DISPOZITIV (`g.api_token_scope == 'device'`);
- **serviciul nativ Android** (butoanele din notificare), cu același token de dispozitiv.

pif-dashboard rulează pe același laptop-server ca asistentul (gunicorn, 127.0.0.1:5000).

## Pe disc: `<UPLOAD_FOLDER>/asistent/`

| fișier | ce ține | scriere |
|---|---|---|
| `registru.json` | ultimul registru urcat de asistent (itemii, sursele, rezumatul veghei) | atomic (tmp + rename) |
| `actiuni.jsonl` | acțiunile lui Ion pe itemi, cu starea (`asteapta` → `consumat`) | atomic, max 500 de rânduri (cad cele consumate) |
| `fir.jsonl` | mesajele firului (Ion și asistentul) | atomic, max 500 (cad întâi cele terminate) |
| `push.json` | tokenurile FCM ale dispozitivelor, drepturi 600 | atomic, max 20 |
| `push-rezultate.json` | rezultatul ultimelor trimiteri FCM (trimise, erori), drepturi 600 (v1.9) | atomic, ultimele 20 |
| `prezenta.json` | ultima raportare a fiecărei mașini (v1.1) | atomic |
| `detalii/<id>.md` | detaliile (Markdown) unui mesaj al asistentului, un fișier per mesaj (v1.2) | atomic, drepturi 600; cade cu mesajul |
| `atasamente/<id>.<ext>` | fișierele atașate mesajelor (v1.7: poze, PDF; v1.13: + GIF, xlsx, docx, pptx, md, csv, txt; v1.19: + wav, mp3, ogg, m4a, mp4, webm), un fișier per atașament | atomic, drepturi 600; **nu se șterg** (vezi v1.7, „Retenție”) |
| `atasamente/<id>.json` | numele păstrat, tipul, mărimea, sha256 și momentul unui atașament (v1.13); lipsește la cele din v1.7 și la cadrele înghețate | atomic, drepturi 600, scris înaintea fișierului de date |
| `asistent.lock` | doar blocarea (fcntl): doi workeri nu rescriu deodată | — |

Ca la `/api/sistem`: fișierele nu intră în backup, nu au schemă; registrul se reface la fiecare rulare a
asistentului, iar firul și tokenurile se pierd doar dacă dispare directorul `uploads/`.

## Itemul din registru

```json
{"id": "<sursa>:<cheie> (≤120)", "sursa": "torqa|mail|sistem|server|netdata|vault|backlog|finante|ci|claude|pagina",
 "titlu": "≤140", "de_ce": "≤200", "gravitate": "critic|urgent|azi|info", "termen": "AAAA-LL-ZZ|null",
 "prima_data": "ISO|null", "stare": "nou|vazut|amanat|gata|ignorat|la_claude", "amanat_pana": "ISO|null",
 "incredere": "proprie|straina", "actiuni": ["gata","amana","ignora","claude"], "link": "opțional"}
```

Momentele ISO au secunde și fus (`Z` sau `+HH:MM`). `de_ce`, `incredere`, `actiuni`, `sursa`, `gravitate`, `stare`
sunt obligatorii; `termen`, `prima_data`, `amanat_pana`, `link` pot lipsi sau fi `null` (se stochează cu `null`).
`link`: cale relativă din vault (fără `/` sau `\` la început, fără `..`, fără `:`, fără `%2e` / `%2f` / `%5c` / `%00`) sau `https://host/...` (cu host, fără `user:parola@`, fără spații). În ambele, fără caractere de control (C0, DEL, C1), separatoare U+2028/2029 și marcaje de direcție (U+061C, U+200E/F, U+202A–202E, U+2066–2069).
`stare = amanat` cere `amanat_pana` (altfel itemul ar fi ascuns pe veci).

## Asistent → backend (token de mașină sau sesiune; tokenul de dispozitiv primește 403)

1. `PUT /api/asistent/registru`
   ```json
   {"v": 1, "generat": "2026-11-22T07:35:00Z", "items": [/* ≤300 itemi */],
    "surse": {"torqa": {"ok": true}, "mail": {"ok": false, "eroare": "≤200"}},
    "veghe": {"generat": "ISO", "total": 46, "ok": 45, "picate": [{"nume": "≤120", "detaliu": "≤200"}]}}
   ```
   `veghe` e opțional. Tot opțional, `veghe.categorii` = `{http|timer|docker|putere|disc|netdata: {"total", "ok"}}`
   (adăugat 2026-11-22, pentru rândurile pe categorie din tabul Server; `ok` ≤ `total`). Validare strictă (câmp necunoscut sau tip greșit → 400 cu calea câmpului; registrul vechi
   rămâne). `generat` mai vechi decât cel stocat → 409 (egal trece: cererea retrimisă e idempotentă). 200 `{"ok": true, "items": N}`.
2. `GET /api/asistent/actiuni?stare=asteapta` (implicit; `consumat` pentru istoric; altceva 400) →
   `[{"uid","ts","item_id","actiune","zile","din"}]` (`din`: `pagina|notificare`), cele mai vechi întâi.
3. `POST /api/asistent/actiuni/<uid>/consumat` `{"rezultat": "ok|fail", "mesaj": "≤300 opțional"}` → 200 `{"ok", "uid"}`;
   uid necunoscut 404; deja consumat 409 (o retrimitere nu rescrie rezultatul).
4. `POST /api/asistent/fir` (mesaj al asistentului; `cine` obligatoriu, cu tokenul de mașină)
   ```json
   {"cine": "asistent", "tip": "brief|alerta|raspuns|lucreaza|rezultat|info", "text": "≤2000", "titlu": "≤140 opțional",
    "item_id": "opțional", "task_id": "opțional", "link": "opțional: cale relativă din vault sau https://",
    "butoane": ["claude","gata","amana","ignora","deschide"], "raspuns_la": "id mesaj opțional",
    "push": {"prioritate": "urgent|normal|silent"}}
   ```
   → 201 `{"id": "m_<hex>", "push": {"incercat": true, "trimise": 1, "erori": [], "motiv": null}}`. Fără `push` în cerere nu se
   trimite nimic (`incercat: false`, `motiv: null`). `push: {}` înseamnă prioritate `normal`. `motiv`: `fcm_neconfigurat`
   (lipsește cheia de service account) sau `fara_tokenuri`. Când `trimise == 0`, asistentul cade pe Telegram (rezerva rămâne).
   Orele de liniște (2026-12-05, `ASISTENT_LINISTE`, implicit `22:00-07:30`, ora României): în interval, o notificare `normal`
   pleacă `silent` (fără sunet); `urgent` și `silent` rămân. Mesajul din fir nu se schimbă, doar notificarea (`prioritate_cu_liniste`).
5. `GET /api/asistent/fir/noi` → lista mesajelor lui Ion cu `stare: "nou"`, cele mai vechi întâi.
6. `POST /api/asistent/fir/<id>/stare` `{"stare": "preluat|gata|eroare", "task_id": "≤80 opțional", "mesaj": "≤300 opțional"}` →
   200 `{"ok", "id", "stare"}`; 404 necunoscut; tranziții permise: nou→preluat, preluat→gata|eroare, nou→gata|eroare; aceeași stare
   a doua oară: 200 fără rescriere; orice altceva (și un mesaj al asistentului, care n-are stare): 409. `task_id` și `mesaj`
   se păstrează pe mesaj (`task_id`, `stare_detaliu`).

## Torqa → backend (sesiune sau token de dispozitiv)

7. `GET /api/asistent` →
   ```json
   {"v": 1, "acum": "ISO",
    "registru": {"generat": "ISO|null", "vechime_min": 3, "items": [/* doar activi */], "surse": {}},
    "veghe": {"generat": "ISO", "total": 46, "ok": 45, "picate": []},
    "fir": [/* ultimele 100 de mesaje, cele mai vechi întâi */],
    "actiuni_in_asteptare": [{"uid", "item_id", "actiune"}],
    "push": {"configurat": true}}
   ```
   Itemi activi: stare `nou` sau `vazut`, sau `amanat` cu `amanat_pana` trecut; `gata`, `ignorat`, `la_claude` și amânatul
   din viitor sunt ascunși. Fără registru urcat: `registru.generat = null`, `vechime_min = null`, `items = []`, `veghe = null`
   (pagina arată „Assistant hasn't reported yet”). Tokenurile FCM nu ies niciodată prin GET.
8. `POST /api/asistent/actiune` `{"item_id": "…", "actiune": "gata|amana|ignora|claude|nu_util", "zile": 1-31 opțional, "din": "pagina|notificare"}`
   → 201 `{"uid"}`. Itemul trebuie să existe în registru (404), iar `actiune` să fie în `item.actiuni` (`nu_util` e mereu permis;
   altfel 400). Itemul trebuie să fie **activ** (aceleași reguli ca în `GET`: `nou`, `vazut` sau `amanat` expirat), altfel 409: a doua apăsare
   pe butonul din notificare, după ce asistentul a trecut itemul la `la_claude`, nu face al doilea task. `zile` doar la `amana` (implicit 1; altfel 400). `din` implicit `pagina`. O a doua acțiune pe același item cât
   prima așteaptă → 409 (deci o cerere retrimisă nu dublează nimic).
   **Itemii din fir (2026-11-22, aditiv):** un `item_id` purtat de un mesaj al asistentului din fir (`rezultat`, `alerta`) e acționabil și când
   nu mai e în registru (taskul Torqa închis scoate itemul din registru, dar mesajul rămâne cu butoanele lui; 10 × 404 pe `claude:<task>` în
   jurnalul din 22.11). Acțiunile permise sunt reuniunea `butoane` a mesajelor care îl poartă, fără `deschide` (`nu_util` mereu); itemul nu mai
   are stare de verificat. 404 rămâne doar când nici registrul, nici firul nu-l știu. Un item din registru își păstrează regulile, cu o
   excepție: dacă e și în fir și e deja `gata` (sau `ignorat`), aceeași acțiune (`gata`, respectiv `ignora`) se acceptă din nou, ca un
   dublu-tap pe Done să nu dea 409; asistentul o aplică idempotent. Retrimitere: cât prima așteaptă → 409; după consum → 201 nou.
9. `POST /api/asistent/fir` (mesaj al lui Ion; cu sesiune sau token de dispozitiv, `cine` e forțat `ion`)
   `{"text": "≤2000, nevid", "sursa": "scris|dictat (implicit scris)", "raspuns_la": "opțional"}` → 201 `{"id"}`. Mesajul primește
   `stare: "nou"`. Limită: 30 de mesaje pe oră → 429 cu `Retry-After`. Cu `cine: "asistent"` sesiunea și dispozitivul primesc 403;
   `cine` altceva decât `ion` → 400. **Retrimiterea aceluiași mesaj îl dublează** (contractul n-are cheie de idempotență).
10. `POST /api/asistent/push/token` `{"token": "≤4096, ASCII fără spații", "platforma": "android", "aplicatie": "org.iupif.torqa", "versiune": "≤40 opțional"}`
    → 200 `{"ok": true}` (upsert pe token, cu `ultima_vedere`; idempotent; rămân cele mai recent văzute 20).
    `DELETE /api/asistent/push/token` `{"token"}` → 200 `{"ok", "scos"}` (un token necunoscut dă tot 200).

## Mesajul din fir (cum îl întoarce GET)

```json
{"id": "m_ab12cd", "ts": "ISO", "cine": "ion|asistent", "tip": "mesaj|brief|alerta|raspuns|lucreaza|rezultat|info",
 "titlu": null, "text": "…", "sursa": "scris|dictat|null", "item_id": null, "task_id": null, "link": null,
 "butoane": [], "raspuns_la": null, "stare": "nou|preluat|gata|eroare|null", "stare_detaliu": null,
 "via": "sesiune|dispozitiv|masina|null"}
```

`stare_detaliu` (aditiv): `mesaj`-ul de la `POST .../stare`. `via` (aditiv): de unde vine mesajul lui Ion, pus de server după felul
autentificării (sesiune cu PIN, token de dispozitiv, token de mașină); `null` la mesajele asistentului. Clientul nu-l poate trimite (400).
`actualizat` (aditiv, v1.5): momentul ultimei editări (`PUT /api/asistent/fir/<id>`), `null` cât mesajul n-a fost editat.
`pasi` (listă, `[]`), `durata_s` (întreg sau `null`), `oprire_ceruta` (ISO sau `null`) și `atasamente` (listă de id-uri, `[]`) (aditiv, v1.7): vezi secțiunea „v1.7”.
`fisiere` (listă de `{id, nume, tip, marime}`, `[]`) (aditiv, v1.13): vezi secțiunea „v1.13”.
`loc` (`chat|lucru|activitate|sistem|idei`, pe fiecare mesaj) (aditiv, v1.14): vezi secțiunea „v1.14”.

## Push FCM (în backend)

- Cheia: `FCM_SERVICE_ACCOUNT_FILE` (JSON de service account, 600, în afara repo-ului). Fără ea sau cu un fișier ilizibil:
  `push.configurat = false`, `motiv: fcm_neconfigurat`, nicio eroare 5xx.
- FCM HTTP v1: OAuth2 cu JWT RS256 semnat de cheia contului (scope `https://www.googleapis.com/auth/firebase.messaging`), tokenul de
  acces ținut în memorie până expiră (reluat cu 60 s înainte; aruncat la 401); `POST https://fcm.googleapis.com/v1/projects/<project_id>/messages:send`.
- **Fără dependențe noi.** Semnătura RS256 e `pow(mesaj, d, n)` peste blocul PKCS#1 v1.5, în `blueprints/fcm.py`, cu biblioteca standard;
  se verifică imediat cu cheia publică și, în teste, e identică bit cu bit cu cea din `openssl dgst -sha256 -sign`. Nici `cryptography`
  (rămasă de la web push, interzisă de `teste/test_cerinte.py`), nici PyJWT n-au intrat în `requirements.txt`.
- Timp: tot apelul (token OAuth + toate trimiterile) are plafon de 10 s, fiecare cerere cel mult 8 s și cât a rămas din buget. Plafonul e pe TOATĂ cererea
  (conectare, antete, corp), nu pe operația de socket: `http.client` cu un cronometru care taie socketul (cu `urlopen(timeout=)`, un răspuns trimis
  un octet la 3 s ținea 117 s).
  O eroare (rețea, 4xx/5xx, timeout) nu ridică nimic: intră în `push.erori` (cel mult 10, fiecare ≤200 de caractere, cu doar ultimele 6
  caractere ale tokenului; textul erorilor `urllib` nu se copiază). Trimiterea rulează cu blocarea fișierelor eliberată.
- Mesaj DOAR de date (ca serviciul nativ să-l primească și cu aplicația închisă), toate valorile string:
  ```json
  {"message": {"token": "…", "android": {"priority": "HIGH pentru urgent, NORMAL altfel", "ttl": "86400s"},
   "data": {"v": "1", "tip": "alerta", "msg_id": "m_ab12cd", "titlu": "…", "text": "…", "item_id": "…",
            "butoane": "claude,amana,deschide", "prioritate": "urgent|normal|silent",
            "deschide": "/system?tab=asistent&msg=m_ab12cd"}}}
  ```
  `titlu` și `item_id` lipsă devin `""`. `data` are 4096 de octeți pe tot (chei și valori): `text` se taie la cel mai lung prefix (pe caractere, fără să rupă
  un caracter UTF-8, cu `…` la capăt) cu care `data` serializat rămâne sub 4000 de octeți; în fir rămâne întreg.
- Tokenul pe care FCM îl respinge cu `UNREGISTERED` / 404, sau cu 400 `INVALID_ARGUMENT` pe câmpul `message.token` (`fieldViolations`), se scoate din
  `push.json`; un `INVALID_ARGUMENT` pe alt câmp nu (mesajul e prost, nu tokenul). Răspunsurile de eroare cu altă formă decât cea așteptată se citesc defensiv.

## Date și erori de disc

- Un corp cu surogat Unicode izolat (`\ud83d`) dă 400 cu calea câmpului (altfel scrierea UTF-8 ar fi dat 500).
- Rândurile din `.jsonl` se despart doar la `\n` (`splitlines` rupea un mesaj care conține U+2028 / U+0085).
- Citirea dinaintea unei scrieri se face sub blocare și e **strictă**: o eroare de citire a fișierului (permisiuni, disc) dă 500 fără nicio scriere,
  ca firul sau tokenurile să nu fie rescrise de la zero. Ce nu se poate citi (rânduri JSON stricate, `push.json` ilizibil ca JSON, intrări de token cu
  altă formă) se păstrează, o singură dată fiecare, în `<fișier>.corupt` (drepturi 600, cu rând în log), apoi se rescrie fișierul cu ce a rămas valid.
  Citirile simple (`GET`) cu un fișier ilizibil dau listă goală, nu 500. Un `registru.json` stricat se înlocuiește la următorul `PUT`.

## Acces

Rutele 1–6 refuză tokenul de dispozitiv cu **403** (verificare în rută, nu în `DEVICE_TOKEN_DENIED`, care dă 401: contractul cere 403).
Sesiunea și tokenul de mașină trec. `POST /api/asistent/fir` e deschis dispozitivului doar pentru mesajul lui Ion. Fără autentificare, 401 peste tot.
Erorile au forma depozitului, `{"error": "<text>"}`, iar fiecare cerere eșuată lasă un rând în log (metodă, cale, status, motiv; nu corpul).

## Android (torqa-sp)

- Canale: `asistent-urgent` (sunet, importanță HIGH), `asistent-rezultat` (DEFAULT), `asistent-brief` (LOW, fără sunet).
- Butoane: `claude` → „Give to Claude”, `amana` → „Tomorrow” (zile=1), `gata` → „Done”, `ignora` → „Ignore”,
  `deschide` → „Open” (deschide `deschide` în aplicație). Butonul face `POST /api/asistent/actiune` cu `din: notificare`
  din receiver-ul nativ, cu tokenul de dispozitiv, apoi schimbă notificarea în „Sent to Claude ✓” / „Tomorrow ✓” sau o
  închide; la eroare de rețea: „Couldn't send, open Torqa”.

## v1.1 (2026-11-22, aditiv): ce a cerut hub-ul System

Cerințele lui Ion și designul: Knowledge, `references/decizii/2026-11-22-system-hub.md`. Nicio rută din v1 nu se schimbă; un Torqa
vechi ignoră câmpurile noi. O rută nouă (`PUT /api/asistent/prezenta/<masina>`, a unsprezecea), fără schemă și fără migrare.
Mașinile au id-uri fixe: `server` (Server), `pc-job` (PC job), `ionpc` (IONPC).

**Mesajul lui Ion** (`POST /api/asistent/fir`), câmpuri noi opționale:
- `ref`: `{"tip": "item|decizie|verificare|job|istoric" (din v1.6 și `task|proiect`), "id": "≤160", "titlu": "≤140", "sursa": "≤40", "masina": "server|pc-job|ionpc",
  "mod": "discuta|raspuns"}`. `tip`, `id`, `titlu` obligatorii; `sursa`, `masina` și `mod` pot lipsi **sau fi `null`** (`mod` lipsă/`null` = `discuta`): serverul
  întoarce ref-ul cu `sursa: null`, `masina: null` și `mod` pus, iar asistentul (pe răspuns, din `fir/noi`) și Torqa (din `GET`) îl retrimit
  neschimbat.
  `mod: raspuns` doar la `tip: decizie` (400 `corpul.ref.mod`). Se stochează cu toate cheile și se întoarce în `GET` și în `fir/noi`.
- `tinta`: `auto|server|pc-job|ionpc` (implicit `auto`; mesajele de dinainte de v1.1 se întorc tot cu `auto`).
- `alegere` (≤40): doar cu `raspuns_la` (400 `corpul.alegere`); răspunsul lui Ion la o întrebare, vezi mai jos.
- `ref`, `tinta` și `alegere` pot fi `null` = lipsă (`raspuns_la: null` rămâne 400, ca în v1).

**Mesajul asistentului**, câmpuri și tipuri noi:
- `tip` primește `intrebare` (unde să ruleze) și `asteapta` (taskul așteaptă o mașină oprită). Acestea două **cer** `optiuni`: 1–4 de
  `{"id": "≤40", "eticheta": "≤60"}`, id-uri unice; alte tipuri nu primesc `optiuni` (400 `corpul.optiuni`). Serverul nu fixează
  vocabularul id-urilor (mașini la `intrebare`; `server` și `anuleaza` la `asteapta`): îl fixează asistentul.
- `masina` (`server|pc-job|ionpc`, pe orice tip; contractul o folosește la `lucreaza`, `rezultat`, `asteapta`) și `ref` (aceeași schemă),
  opționale; `null` = lipsă, ca la celelalte câmpuri ale asistentului.
- Mesajul din `GET`/`fir/noi` are mereu cheile `ref`, `tinta`, `alegere`, `optiuni` (`[]` când nu sunt), `masina`, `raspuns`.

**Răspunsul lui Ion la o întrebare:** un mesaj obișnuit cu `raspuns_la: <id întrebare>` și `alegere: <id opțiune>` (`text` = eticheta).
Verificări, sub blocarea firului: întrebarea nu există → **404**; nu e un mesaj al asistentului de tip `intrebare`/`asteapta` → **409**;
a primit deja răspuns → **409**; `alegere` nu e între `optiuni` → **400** (`corpul.alegere`, întrebarea rămâne deschisă); 30 pe oră → 429.
Plafonul de 500 de mesaje: o `intrebare`/`asteapta` fără răspuns se tratează ca muncă deschisă (ca mesajele lui Ion `nou`/`preluat`) și
nu cade înaintea mesajelor terminate; întrebarea la care se răspunde în scrierea curentă nu cade în ea, ca răspunsul să nu dea 404 și ca Torqa să-i
vadă butonul ales. Cu 500 de mesaje toate deschise cade cel mai vechi, ca în v1. Dacă trece: întrebarea primește `raspuns: {"optiune", "ts"}` și mesajul lui Ion (`stare: "nou"`, același `ts`) se adaugă în
**aceeași** scriere atomică a `fir.jsonl` (un singur `_scrie_fir`, sub aceeași blocare): nu există o stare cu răspunsul fără mesaj sau
mesajul fără răspuns, iar două cereri simultane (două workere, dublu-tap) dau exact un 201 și un 409. Un `raspuns_la` fără `alegere` rămâne
un reply obișnuit, ca în v1. **Retrimitere:** a doua cerere pentru aceeași întrebare dă 409 (clientul îl tratează ca „deja trimis”).

**Prezența:** `PUT /api/asistent/prezenta/<masina>` `{"activ": bool, "idle_s": număr finit 0..10^9, "versiune": "≤40 opțional, null = lipsă"}` → 200 `{"ok", "masina"}`.
`idle_s` poate fi float (scripturile îl citesc din `gdbus` / `xprintidle` așa) și se rotunjește **în jos** la întreg înainte de comparații și
de stocare (900,9 → 900, încă activ); negativ, `NaN`, `Infinity`, bool, text sau peste 10^9 dau 400. Token de mașină sau sesiune; tokenul de dispozitiv 403; mașină necunoscută 404; câmp necunoscut sau tip greșit 400. Starea stă în
`prezenta.json` (`{"masini": {id: {ultima, activ, idle_s, versiune}}}`), scris atomic sub aceeași blocare; `ultima` o pune serverul. Idempotent:
cererea repetată lasă aceeași stare, doar `ultima` avansează. Un fișier ilizibil ca JSON se tratează ca „nicio mașină n-a raportat” și se
rescrie la următoarea raportare (se reface în cel mult un minut); o eroare de citire a discului dă 500 la scriere, fără rescriere.
`GET /api/asistent` primește `masini`, mereu trei, în ordinea `server`, `pc-job`, `ionpc`:
`{"id", "nume", "stare": "activ|online|offline", "ultima": "ISO|null", "idle_min": int|null}`. `online` = ultima raportare în ultimele
**180 s** (inclusiv 180); `activ` = online, `activ: true` și `idle_s` ≤ **900** (inclusiv 900); altfel `offline` (și `ultima` rămâne ultima
raportare). Mașina care n-a raportat niciodată: `offline`, `ultima: null`. `idle_min` = `idle_s // 60` cât e online, `null` când e offline
(valoarea veche ar induce în eroare). Ceasul serverului dat înapoi (`ultima` în viitor) nu scoate mașina din `online`.

**v1.3, `claude` în prezență (opțional, aditiv):** PC-ul poate adăuga în PUT `"claude": {"logat": bool, "expira": "ISO cu fus"|null, "verificat":
"ISO cu fus"|null}` = loginul Claude CLI de pe el (`claude auth status`, citit de `tools/asistent/prezenta.py` cel mult o dată la 15 minute).
Motivul (2026-11-22): un login expirat pe IONPC a picat două taskuri fără ca nimic să avertizeze. Validare strictă (`logat` boolean obligatoriu,
câmp necunoscut sau moment fără fus 400, cu calea câmpului); `claude: null` = lipsă. Se stochează în `prezenta.json` doar când e trimis, iar
raportarea următoare înlocuiește rândul întreg. `GET /api/asistent` → `masini[]` primește `claude: {logat, expira, verificat}` **doar** la mașinile
care l-au raportat; cheia lipsește altfel (nimic nu se schimbă pentru un client vechi), iar un rând stocat cu `claude` stricat se ignoră, nu dă 500.
Compatibil și în sens invers: un dashboard fără v1.3 respinge câmpul cu 400 („camp necunoscut”), iar `prezenta.py` repetă PUT-ul o dată fără el.
Serverul nu hotărăște nimic din el: asistentul (Knowledge, `atentie.masini_stare`) nu oferă o mașină delogată ca activă și spune în fir „Claude pe
<PC> e delogat”. Loginul serverului rămâne la `veghe.py`, nu aici.

Ce nu face serverul (neschimbat): nu execută text liber și nu primește opțiuni inventate la `/api/sistem/decizie`; rutarea pe mașini,
Ce nu face serverul (neschimbat; din 2026-11-22 `/api/sistem/decizie` primește și `backlog:E-NNN` cu trei opțiuni fixe, vezi `2026-11-22-backlog-in-system.md`): nu execută text liber și nu primește opțiuni inventate la `/api/sistem/decizie`; rutarea pe mașini,
coada și închiderea deciziei în ledger sunt ale asistentului. Push-ul FCM al unui mesaj `intrebare`/`asteapta` poartă `tip` nou în `data`;
serviciul nativ Android trebuie să-l cunoască înainte ca asistentul să ceară `push` pe ele.

Rollback: `git revert` al commitului v1.1; `prezenta.json` se poate șterge. Câmpurile deja scrise în `fir.jsonl` rămân inofensive (v1 le ignoră).

## v1.2 (2026-11-22, aditiv): detaliile unui mesaj al asistentului

Ion: când deschide un rezultat în Torqa vrea să vadă și răspunsul lui Claude, nu doar rezumatul din mesaj și calea livrabilului din vault
(pe care Torqa nu o poate citi). Contractul și ce pune asistentul în detalii: Knowledge, `tools/asistent/atentie.py`. Două rute noi (a douăsprezecea
și a treisprezecea), fără schemă și fără migrare; un Torqa vechi ignoră `are_detalii`.

- **`POST /api/asistent/fir`** (mesajul asistentului) primește `detalii`, opțional, `null` = lipsă: text Markdown, **1–65 536 de caractere după strip**
  (se stochează fără spațiile de la capete), fără surogate singure (400 `corpul.detalii`, ca la orice câmp). La mesajul lui Ion câmpul nu există
  (400 „câmp necunoscut”). Corpul acestei rute are plafon de 1 MiB doar când vine cu token de mașină **și** e mesaj al asistentului (65 536 de caractere pot ajunge la ~786 KB scăpate în JSON);
  orice altceva (mesajul lui Ion cu sesiune, dispozitiv sau token de mașină cu `cine=ion`, un corp fără `cine`) rămâne la 32 KB, 413 (la tokenul de mașină `cine` se
  află după parsare, deci corpul se citește o dată, cu plafon de 1 MiB, și se măsoară în octeți, și fără `Content-Length`).
- **`PUT /api/asistent/fir/<id>/detalii`** `{"detalii": "…" | null}` → 200 `{"ok", "id", "are_detalii"}`. Token de mașină sau sesiune; dispozitivul 403; fără
  autentificare 401. Mesaj inexistent (și unul scos din fir la plafon) → 404; mesajul lui Ion → 409; corp invalid (cheia lipsește, câmp în plus, tip greșit,
  gol după strip, peste limită, surogat) → 400 cu calea; corp peste 1 MiB → 413. `null` șterge fișierul (200 și când nu exista, dar mesajul trebuie să existe).
  **Idempotent:** aceeași cerere de două ori lasă același fișier (doar `ts` avansează).
- **`GET /api/asistent/fir/<id>/detalii`** (sesiune, token de dispozitiv sau de mașină) → 200 `{"id", "detalii", "ts"}`; `ts` = momentul scrierii, după ceasul
  aplicației (e data modificării fișierului, pusă la scriere). 404 când mesajul nu e în fir sau n-are detalii; 500 la un fișier care nu se poate citi.
- **`GET /api/asistent` și `fir/noi`:** fiecare mesaj are `are_detalii: true|false` (o singură listare a directorului `detalii/` pe cerere). Mesajele
  scrise înainte de v1.2 și cele ale lui Ion dau `false`. Detaliile nu intră în `fir.jsonl`, deci `GET`-ul rămâne mic.
- **Fișierul:** `detalii/<id>.md`, UTF-8, scris atomic (aceeași cale ca firul: tmp, fsync, rename; drepturi 600). Id-ul trebuie să fie `m_<6–16 cifre hex>`
  (altfel 404 în rută și `ValueError` în funcțiile de disc), deci numele nu poate ieși din `detalii/`.
- **Plafonul de 500 și cursa:** fișierul unui mesaj se scrie și se șterge **doar sub aceeași blocare ca firul** (`_blocat()`), iar PUT-ul își caută mesajul în
  fir sub acea blocare. După fiecare scriere a firului (`_scrie_fir`, singurul loc unde un mesaj iese din fir: plafonul), se șterg fișierele al căror mesaj nu mai
  e în fir. Deci: PUT înainte de scrierea care scoate mesajul → fișierul e șters de ea; PUT după → 404, nimic scris. Nu poate rămâne fișier orfan nici dacă
  procesul se oprește între fișier și fir (la `POST` cu `detalii` fișierul se scrie întâi; dacă scrierea firului pică, fișierul se scoate și răspunsul e 500 fără urme),
  fiindcă următoarea scriere a firului mătură orice fișier fără mesaj. O ștergere care pică (permisiuni) nu strică scrierea firului: se loghează și se reia la următoarea.
  **Linii ilizibile:** o scriere a cărei citire a mutat linii stricate în `fir.jsonl.corupt` nu mătură deloc (se loghează), iar mătura nu șterge niciodată un fișier al
  cărui id apare în `fir.jsonl.corupt` (mesajul lui a fost mutat acolo ca ilizibil: cine repară linia își găsește detaliile; un `.corupt` ilizibil oprește ștergerea orfanilor).
  Prețul: un astfel de fișier rămâne până îl șterge cineva de mână. **`.tmp` rămase** de la un proces mort (`m_<hex>.md.<6 hex>.tmp`) mai vechi de 5 minute se șterg la
  aceeași trecere; restul numelor din `detalii/` nu se ating.
- **Backup:** `uploads/asistent/` nu intră în backup azi (nici `fir.jsonl`, `registru.json`, `push.json`): `/api/backup` e doar tabele din baza SQLite, iar
  `backup_db.py` copiază doar `pif_dashboard.db`. Nu l-am schimbat: detaliile se pot reface (asistentul le completează din livrabilele din vault cu
  `atentie.py detalii --completeaza`), deci pierderea lor costă o rulare, nu date. Ce face copia de pe disc a serverului, dincolo de scripturile din repo, e neverificat.

Rollback: `git revert` al commitului v1.2; fișierele din `detalii/` se pot șterge (`rm -r uploads/asistent/detalii`), iar `are_detalii` dispare din răspuns.
Mesajele cu `detalii` deja scrise rămân valide pentru v1.1 (câmpul nu stă în `fir.jsonl`).

## v1.4 (2026-11-26, aditiv): răspunsurile rapide

Ion, ideea din „Probleme/idei Torqa”: „asistentul să propună butoane de răspuns rapid”. Opțiunile v1.1 rămân pentru decizii (`intrebare`,
`asteapta`, cu `alegere` legată de id); răspunsurile rapide sunt pentru conversație și nu leagă nimic pe server.

- **`POST /api/asistent/fir`** (mesajul asistentului, tip `raspuns` sau `info`) primește `sugestii`, opțional, `null` = lipsă: **1–3 texte**, fiecare
  1–40 de caractere după strip, fără caractere de control, unice fără deosebire de majuscule. Se stochează fără spațiile de la capete. La alt tip
  (inclusiv `intrebare`/`asteapta`) → 400 `corpul.sugestii: doar la raspuns|info`; la mesajul lui Ion → 400 „câmp necunoscut”.
- **`GET /api/asistent` și `fir/noi`:** fiecare mesaj are `sugestii` (lista; `[]` la mesajele fără ele, la cele vechi și la ale lui Ion).
- **Torqa:** arată sugestiile ca butoane sub ultimul mesaj al asistentului, cât Ion n-a scris nimic după el. Apăsarea trimite textul ca mesaj
  obișnuit al lui Ion, cu `raspuns_la` = id-ul mesajului cu sugestii (fără `alegere`); serverul nu-l tratează altfel decât un mesaj scris.
- **Asistentul** (Knowledge, `tools/asistent/conducator.py`): conducătorul scrie sugestiile pe ultimul rând al răspunsului; un dashboard fără v1.4
  respinge câmpul cu 400, iar asistentul repetă POST-ul o dată fără el.

Fără schemă, fără migrare, fără rută nouă. Rollback: `git revert` al commitului v1.4; câmpul deja scris în `fir.jsonl` rămâne inofensiv (`_mesaj`
nu-l mai întoarce).

## v1.5 (2026-11-26, aditiv): mesajul `lucreaza` se actualizează pe loc

Ion vrea asistentul transparent, dar fără bombardament de notificări. În loc de trei mesaje pe o lucrare („am pus-o”, „lucrează”, „gata”),
asistentul ține **un singur** mesaj `lucreaza` pe lucrare și îl rescrie pe loc („așteaptă pe PC job, offline de la 19:44”, „lucrează pe IONPC
din 21:40, minutul 12: <pasul>”); rezultatul final rămâne mesaj nou `rezultat`. Torqa citește tot firul la fiecare reîmprospătare
(`GET /api/asistent`), deci un mesaj editat se vede fără nicio schimbare în client. O rută nouă, fără schemă și fără migrare.

- **`PUT /api/asistent/fir/<id>`** `{"text": "…", "titlu": "…" | null}` → 200 `{"ok": true, "id", "actualizat"}`. `text` obligatoriu, **1–2000 de
  caractere după strip** (se stochează fără spațiile de la capete), fără surogate singure. `titlu` opțional: lipsă = rămâne, `null` = se șterge,
  altfel 1–140 de caractere (nevid, tot fără spațiile de la capete). Alt câmp (`detalii`, `tip`, …) → 400 cu calea (`corpul.<câmp>: camp necunoscut`),
  ca la restul rutelor. Corp peste 32 KB → 413.
- **Acces:** token de mașină sau sesiune; tokenul de dispozitiv 403; fără autentificare 401. Id care nu e `m_<6–16 cifre hex>` sau mesaj inexistent
  (și unul scos din fir la plafonul de 500) → 404. **Doar mesajele asistentului de tip `lucreaza`** se pot edita: orice alt tip și mesajul lui Ion → 409.
  Corpul se validează înaintea mesajului, deci un corp invalid dă 400 chiar și pe un mesaj de alt tip.
- **Efect:** înlocuiește `text` (și `titlu` dacă e în corp) și pune `actualizat` = acum (ISO UTC cu `Z`). `ts` rămâne momentul creării, deci mesajul nu se
  mută în fir. Mesajul se caută și firul se rescrie sub aceeași blocare (`_blocat`, citire + `_scrie_fir`), deci o editare nu pierde un mesaj scris
  concomitent și un mesaj scos la plafon nu poate fi „reînviat”. Detaliile (`detalii/<id>.md`), butoanele și restul câmpurilor nu se ating. **Fără push, niciodată**
  (răspunsul nu are cheia `push`).
- **Idempotență:** aceeași cerere de două ori lasă același text. O actualizare cu text identic (și titlu identic, dacă e în corp) cu cel de pe disc **nu
  rescrie firul**: 200 cu `actualizat` vechi, adică `null` pe un mesaj care n-a fost încă editat. Deci `actualizat` avansează doar la o schimbare reală.
  Altfel nu există limită nouă de rată: o lucrare poate actualiza des.
- **`GET /api/asistent` și `fir/noi`:** fiecare mesaj are `actualizat` (`null` la mesajele needitate, la cele vechi și la ale lui Ion).
- **Compatibilitate:** un Torqa fără v1.5 ignoră `actualizat`; un dashboard fără v1.5 răspunde 404 la PUT, iar asistentul cade pe mesaj nou.

Fără schemă, fără migrare. Rollback: `git revert` al commitului v1.5; `actualizat` deja scris în `fir.jsonl` rămâne inofensiv (`_mesaj` nu-l mai întoarce),
iar textele editate rămân cele din urmă.

## v1.6 (2026-11-29, aditiv): asistentul din orice ecran Torqa, cu ce e deschis ca context

Ion vrea să cheme asistentul din orice ecran al Torqa, iar mesajul să poarte ca referință taskul sau proiectul deschis. `ref.tip` primea până acum
doar `item|decizie|verificare|job|istoric`; orice altă valoare dădea 400. Fără rută nouă, fără schemă, fără migrare.

- **`ref.tip`** (`TIPURI_REF`, `blueprints/asistent.py`) primește `task` și `proiect`. Restul lui `ref` nu se schimbă: `id` ≤ 160, `titlu` ≤ 140, `sursa` ≤ 40
  text liber (clientul trimite `pif` sau `torqa`), `masina`, `mod`. `mod: raspuns` rămâne doar la `tip: decizie` (400 `corpul.ref.mod` la `task` și `proiect`),
  iar un tip necunoscut rămâne 400 `corpul.ref.tip`. Se stochează și se întoarce în `GET` și `fir/noi` cum a fost trimis (cu `sursa`/`masina` `null` și `mod` pus, ca în v1.1).
- **Aceeași validare pentru mesajul asistentului:** `POST /api/asistent/fir` cu `cine: asistent` trece `ref` prin același `_ref`, deci primește aceleași tipuri
  (asistentul își retrimite `ref`-ul din `fir/noi`, deci trebuie să-l primească și când e `task` sau `proiect`).
- **`GET /api/asistent`** primește `ref_tipuri`: lista tipurilor de `ref` pe care le primește serverul, în ordinea din `TIPURI_REF`
  (`["item","decizie","verificare","job","istoric","task","proiect"]`). Un server fără v1.6 nu are cheia; clientul care n-o găsește trimite doar tipurile din v1.1
  (un `task` ar primi 400 acolo). Torqa decide deci pe răspunsul serverului, nu pe o versiune cusută în client.
- **Compatibilitate:** un Torqa fără v1.6 ignoră `ref_tipuri` și nu trimite tipurile noi; un Torqa v1.6 pe un dashboard fără v1.6 nu găsește `ref_tipuri` și
  rămâne la tipurile vechi. Un mesaj cu `ref.tip: task|proiect` deja scris rămâne citibil de un client vechi ca text, dar un client care îi retrimite `ref`-ul
  pe un dashboard fără v1.6 primește 400; de aceea clientul nu trimite tipurile noi fără `ref_tipuri`.
- **Asistentul** (Knowledge, `tools/asistent`): primește `ref` cu tipurile noi în `fir/noi`; ce face cu ele (de pildă să deschidă taskul din vault sau din Torqa)
  e decizia lui, serverul doar le duce.

Rollback: `git revert` al commitului v1.6; mesajele deja scrise cu `ref.tip: task|proiect` rămân în `fir.jsonl`, iar la citire nu se validează (`_mesaj` le întoarce
cum sunt), deci nimic nu se strică; doar un client care le-ar retrimite ar primi 400.

## v1.7 (2026-11-29, aditiv): pașii răspunsului, Stop și poze atașate

Ion vrea asistentul din Torqa la fel de comod ca Claude Desktop: răspunsul arată pașii pe care i-a făcut, un buton Stop cât răspunde și poze atașate
mesajului (plăcuța unui drive, afișajul cu o defecțiune). Torqa și asistentul (`tools/asistent` din Knowledge) se scriu în paralel pe contractul de mai jos.
Trei rute noi, două câmpuri pe mesajul asistentului, unul pe mesajul lui Ion; fără schemă și fără migrare (firul rămâne `fir.jsonl`, atașamentele sunt fișiere).

**1. Pașii unui răspuns.** Mesajul asistentului de tip `raspuns`, `info` sau `rezultat` (`POST /api/asistent/fir`, token de mașină) poate purta:
- `pasi`: listă de cel mult 30 de `{"unealta": 1–80 de caractere, "eticheta": 1–120}`, fără caractere de control, stocate fără spațiile de la capete; un câmp necunoscut
  într-un pas, un pas gol sau peste limită → 400 cu calea (`corpul.pasi[1].eticheta`). Lista goală e validă.
- `durata_s`: întreg 0–86400 (bool, text sau zecimal → 400).
- Ambele opționale (`null` = lipsă). La alt tip de mesaj (`brief`, `alerta`, `lucreaza`, `intrebare`, `asteapta`) → 400 `corpul.pasi: doar la raspuns|info|rezultat`; mesajul lui Ion nu le primește (camp necunoscut).
- `GET /api/asistent` și `fir/noi` le întorc pe fiecare mesaj: `pasi: []` și `durata_s: null` când lipsesc.

**2. Stop.** Butonul din Torqa cere oprirea răspunsului la un mesaj al lui Ion; asistentul o citește și își oprește lucrul (serverul nu oprește nimic singur).
- `POST /api/asistent/fir/<id>/oprire`: sesiune (cu CSRF) sau orice Bearer valid, inclusiv dispozitivul, ca `POST /fir`. Corpul nu contează. Mesajul `<id>` trebuie să fie al lui Ion
  (`cine: ion`) și să fie `nou` sau `preluat`: se pune `oprire_ceruta: <ts>` pe rândul din fir și răspunsul e **202** `{"id", "oprire_ceruta"}`.
  **Idempotent:** a doua cerere păstrează primul moment, întoarce același 202 și nu rescrie firul. **409** când mesajul e `gata` sau `eroare` (nu mai are ce opri; nu se scrie nimic) sau nu e al lui
  Ion; **404** pentru un id care nu e `m_<hex>` sau nu e în fir; 401 fără token; 500 la eroare de disc.
- `GET /api/asistent/fir/<id>/oprire`: doar token de mașină sau sesiune, ca `fir/noi` (dispozitivul 403) → **200** `{"id", "oprire_ceruta": ts | null}`; 404 necunoscut, 409 mesajul nu e al lui Ion.
  Răspunde la fel și după `gata`/`eroare` (ce s-a scris rămâne). Asistentul îl interoghează cât lucrează la mesaj; limita generală de 60 de cereri pe minut pe IP se aplică (un poll la 2 s are loc).
- `oprire_ceruta` apare pe fiecare mesaj din `GET /api/asistent` și din `fir/noi` (`null` când lipsește, și pe mesajele asistentului).
- `PUT /api/asistent/fir/<id>/live` răspunde `{seq, oprire_ceruta}`: asistentul află de Stop din PUT-ul live pe care îl face oricum și
  cheamă `GET …/oprire` doar când n-a pus nimic live de câteva secunde (o unealtă lungă), ca să nu treacă de limita de 60 de cereri pe minut.

**3. Atașamente.** *(v1.13 extinde tipurile și păstrează numele; ce nu schimbă secțiunea „v1.13” rămâne valabil.)*
- `POST /api/asistent/atasamente`: sesiune (cu CSRF) sau orice Bearer valid; `multipart/form-data`, câmpul `fisier`. Numele fișierului trimis de client nu se folosește și nu se păstrează.
  Tipul se hotărăște **după primii octeți**: JPEG (`FF D8 FF`), PNG (semnătura de 8 octeți), WebP (`RIFF….WEBP`), PDF (`%PDF-` la început). Tipul declarat de client se verifică doar ca filtru:
  în afara `image/jpeg|jpg|png|webp`, `application/pdf`, `application/octet-stream` sau gol → **415**; unul permis dar diferit de octeți se acceptă, iar fișierul rămâne cu tipul din octeți (deci și
  `Content-Type`-ul servit). Octeți care nu sunt niciunul din cele patru → **415**. Până la **10 MB** (10 485 760 de octeți), altfel **413** (verificat din `Content-Length` și, fără el, de werkzeug la
  10 MB + 64 KB; plafonul de 32 KB al corpurilor JSON nu se aplică aici, iar `MAX_CONTENT_LENGTH` general e 200 MB). Câmp lipsă sau fișier gol → **400**. Limită proprie: **20 de încărcări pe oră**,
  a 21-a → **429** cu `Retry-After` (un loc se eliberează când iese din fereastră cea mai veche; se numără fișierele scrise, nu cererile respinse; comună tuturor tokenurilor; numărătoarea vine din data
  modificării fișierelor din `atasamente/`, deci nu are stare separată). Se scrie atomic ca `<UPLOAD_FOLDER>/asistent/atasamente/<id>.<ext>` (`jpg|png|webp|pdf`, drepturi 600), numărătoarea și scrierea sub
  blocarea asistentului. **201** `{"id": "a_<12 hex>", "tip": "image/jpeg|…", "marime": <octeți>}`. **Retrimiterea dublează** fișierul (fără cheie de idempotență, ca la `POST /fir`): clientul
  păstrează id-ul din răspuns. Eroare de disc → 500, fără fișier rămas.
- `GET /api/asistent/atasamente/<id>`: sesiune sau orice Bearer valid (dispozitiv, mașină). Fișierul cu `Content-Type`-ul stabilit la urcare, `Cache-Control: private, max-age=86400`,
  `X-Content-Type-Options: nosniff`, `Content-Disposition: inline`; `ETag` și `If-None-Match` (304), `Range`. **404** pentru orice id care nu se potrivește strict cu `a_[0-9a-f]{12}` (nicio cale din
  id nu ajunge pe disc: `..`, `/`, `%2e`, majuscule, sufix) sau nu are fișier. De notat: `X-Frame-Options: DENY` (antet general al aplicației) rămâne, deci un PDF nu se arată într-un `iframe`;
  clientul îl deschide direct sau îl descarcă.
- Mesajul lui Ion (`POST /api/asistent/fir`, `CAMPURI_FIR_ION`) primește `atasamente`: listă de **1–4** id-uri unice, fiecare cu fișier pe disc; un id necunoscut, în alt format, duplicat, lista goală sau
  peste 4 → **400** cu calea (`corpul.atasamente[1]: atasament necunoscut`), fără nicio scriere în fir. Mesajul rămâne cu `text` obligatoriu (clientul trimite, de pildă, „Ce scrie aici?”). Se stochează pe
  rândul din fir și se întoarce în `GET /api/asistent` și în `fir/noi` ca `atasamente` (`[]` când lipsesc), deci asistentul își ia fișierele cu `GET .../atasamente/<id>` și tokenul de mașină.
  Mesajul asistentului nu primește `atasamente` (camp necunoscut, 400). *(Din v1.13 îl primește; vezi „v1.13”.)*

**4. Capabilități.** `GET /api/asistent` primește `capabilitati: ["ref-task", "pasi", "oprire", "atasamente"]` (și păstrează `ref_tipuri`). Clientul arată Stop, poze și pași doar când cheia lor e în listă;
un dashboard fără v1.7 nu are cheia, iar clientul cade pe comportamentul de dinainte.

**Retenție (neacoperită încă).** Atașamentele **nu se șterg și nu se mătură**: rămân pe disc cât există `uploads/`, chiar dacă mesajul lor a căzut din fir la plafonul de 500. Limita de 20 pe oră și 10 MB pe
fișier dă cel mult 200 MB pe oră în cel mai rău caz; la o poză de telefon (2–5 MB) și câteva pe zi e de ordinul zecilor de MB pe zi. Fișierele nu intră în backup (ca `detalii/` și `uploads/` în general).
Spațiul liber de pe laptop-server nu s-a verificat aici. O mătură (de exemplu fișierele de peste 90 de zile care nu mai sunt în niciun mesaj din fir) e următorul pas și are nevoie de o decizie despre
cât ține Ion pozele; până atunci se urmărește mărimea `uploads/asistent/atasamente/`.

**Compatibilitate.** Un Torqa fără v1.7 ignoră `capabilitati`, `pasi`, `durata_s`, `oprire_ceruta`, `atasamente` din răspunsuri și nu trimite nimic nou; un Torqa v1.7 pe un dashboard fără v1.7 nu găsește
`capabilitati` și rămâne la comportamentul vechi (un `atasamente` trimis acolo ar primi 400). Asistentul fără v1.7 nu trimite `pasi`/`durata_s` și nu citește `oprire`; cu v1.7 pe un dashboard vechi, `pasi`
ar primi 400, deci asistentul trimite câmpurile doar când `capabilitati` le conține.

Rollback: `git revert` al commitului v1.7. Rândurile deja scrise cu `pasi`, `durata_s`, `oprire_ceruta` sau `atasamente` rămân în `fir.jsonl` și nu se validează la citire (un dashboard fără v1.7 nu le întoarce);
fișierele din `atasamente/` rămân pe disc și se pot șterge cu directorul. Fără schemă, fără migrare.

## v1.8 (2026-11-29, aditiv): conversația vocală intră în același fir

Ion vorbește cu asistentul în două feluri: cu vocea (Torq, un agent ElevenLabs care rulează în aplicația Torqa) și în chat (firul `/api/asistent/fir`,
la care răspunde conducătorul de pe laptop-server). Până acum erau două conversații separate: ce spunea în mașină nu apărea în chat, iar conducătorul
nu știa de el. v1.8 pune transcrierea vocală în același fir, ca Ion să o vadă în chat și conducătorul să o poată citi. Când Torq dă o treabă
conducătorului, e mesajul obișnuit al lui Ion cu `sursa: voce`. O rută nouă, un câmp de `sursa`, două câmpuri pe mesaj; fără schemă, fără migrare
(firul rămâne `fir.jsonl`). Torqa și conducătorul (`tools/asistent` din Knowledge) se scriu în paralel pe contractul de mai jos.

- **`sursa: "voce"` pe mesajul obișnuit al lui Ion** (`POST /api/asistent/fir`, `SURSE_MESAJ` = `scris|dictat|voce`): o cerere pe care Torq o dă conducătorului.
  Nimic altceva nu se schimbă: stare `nou`, o preia conducătorul, intră în cele 30 de mesaje pe oră.
- **`POST /api/asistent/fir/voce`**: sesiune (cu CSRF) sau orice Bearer valid (dispozitiv, mașină), ca mesajul lui Ion; fără autentificare 401. Corp strict
  (`{"conversatie": "…", "randuri": [{"n": 0, "cine": "ion", "text": "…"}]}`; câmp necunoscut → 400 cu calea, ca `corpul.randuri[1].n`):
  - `conversatie`: 1–80 de caractere din `A-Za-z0-9_-`; `randuri`: 1–50; `n`: întreg 0–10^9 (bool, text sau zecimal → 400); `cine`: `ion` sau `torq`;
    `text`: 1–2000 de caractere, nevid după strip, fără caractere de control (`\n`, `\t`, `\r` trec, ca la mesajul lui Ion), fără surogate singure.
    Un `n` repetat în aceeași cerere → 400 (două texte pe aceeași cheie nu se pot împăca fără să se piardă unul). Corp peste 2 MiB → 413
    (50 × 2000 de caractere pot fi 1,2 MB cu emoji scăpate). Un rând invalid respinge toată cererea: nu se scrie nimic.
  - `cine: ion` → mesaj `{cine: "ion", tip: "mesaj", sursa: "voce", stare: "gata", via: <din token: sesiune|dispozitiv|masina>, conversatie, n}`. Stare `gata`
    pentru că Torq a răspuns deja: `GET /fir/noi` întoarce doar `stare: nou`, deci conducătorul nu-l preia, iar tranzițiile din `gata` rămân 409.
  - `cine: torq` → mesaj `{cine: "asistent", tip: "raspuns", sursa: "voce", conversatie, n}`, textul cum a fost spus, **fără push** (răspunsul nu are cheia `push`, nu se
    trimite nimic prin FCM: Ion tocmai l-a auzit).
  - **Ordinea:** rândurile unei cereri se scriu în ordinea lui `n`, indiferent de ordinea din corp; `ts` e momentul cererii (același pentru toate).
  - **Idempotență pe `(conversatie, n)`**: un rând cu cheia deja în fir se sare (clientul retrimite după o eroare de rețea), indiferent de `cine`, de text sau de token;
    firul nu se rescrie dacă nu e nimic nou. Răspuns **201** `{"adaugate": k, "sarite": m, "ids": [...]}`; `ids` = doar mesajele nou scrise, în ordinea lui `n`
    (deci `len(ids) == adaugate`). Limită: cheia se caută în fir, care ține 500 de mesaje; un rând căzut din fir la plafon s-ar scrie din nou la o retrimitere.
  - **Limită proprie: 300 de rânduri noi pe oră** (fereastră glisantă, numără rândurile din fir cu `conversatie`, ion și torq la un loc). Peste ea → **429** cu `Retry-After`
    (secundele până iese din fereastră destule rânduri), cererea întreagă se refuză, nu se scrie nimic. Rândurile sărite nu se numără, deci o retrimitere nu atinge plafonul.
    Cele 30 de mesaje ale lui Ion pe oră **nu** numără rândurile vocale (cele cu `conversatie`), iar rândurile vocale nu consumă limita aceea; un mesaj obișnuit al lui Ion, chiar cu `sursa: voce`, o consumă ca înainte.
  - Eroare de disc → 500, firul neatins.
- **`GET /api/asistent` și `fir/noi`:** fiecare mesaj are `sursa` (și la mesajele asistentului: `voce` sau `null`), `conversatie` și `n` (`null` când lipsesc).
- **Mesajul asistentului din `POST /fir` (token de mașină)** păstrează câmpurile de până acum (`CAMPURI_FIR_ASISTENT` nu s-a atins). **Alegere:** `sursa`, `conversatie` și `n` pe el rămân
  „câmp necunoscut” (400): `sursa: voce` pe un mesaj al asistentului există doar prin ruta nouă, unde `cine: torq` o pune serverul; nu am găsit un motiv să o deschidem și pe ruta mașinii.
- **`capabilitati`** în `GET /api/asistent` devine `["ref-task", "pasi", "oprire", "atasamente", "voce"]`. Torqa trimite transcrierea doar când `voce` e în listă.

**Compatibilitate.** Pur aditiv. Un Torqa fără v1.8 ignoră `voce`, `conversatie` și `n`; un Torqa v1.8 pe un dashboard fără v1.8 nu găsește `voce` în `capabilitati` și nu trimite nimic
(ruta ar da 404, iar `sursa: voce` ar da 400). Un client vechi care citește firul vede mesajele vocale ca mesaje obișnuite (ale lui Ion, `gata`, și răspunsuri ale asistentului).
Conducătorul fără v1.8 nu vede rândurile vocale în `fir/noi` (sunt `gata`), deci nu se schimbă nimic pentru el.

**Capcană.** 300 de rânduri pe oră pot umple firul de 500 de mesaje: la plafon cad întâi cele terminate (rândurile vocale ale lui Ion sunt `gata`, deci cad printre primele), nu munca deschisă.
La o conversație vocală lungă, mesajele scrise mai vechi pot ieși mai repede din fir decât înainte.

Rollback: `git revert` al commitului v1.8. Rândurile vocale deja scrise rămân în `fir.jsonl` (cu `conversatie` și `n`, pe care un dashboard fără v1.8 nu le mai întoarce) și se citesc ca mesaje obișnuite;
nimic nu se validează la citire. Fără schemă, fără migrare.

## v1.9 (2026-11-29, aditiv): citire ieftină, un singur flux de evenimente, push în fundal

Etapa 1 din planul Torq (`Knowledge/references/decizii/2026-11-29-torq-asistent-central.md`). Pe server, `GET /api/asistent` (106 KB) era citit la 4–60 s de Torqa
și la 5 s de conducător; fluxul `live/flux` ținea un worker sync până la 60 s (unul singur pe tot serverul); FCM se trimitea în cererea POST, până la 10 s; toți demonii
locali împărțeau un singur coș de 60 de cereri pe minut (123 de 429 într-o săptămână, cu un POST pierdut). Fără schemă, fără migrare; pur aditiv pentru clienții de azi,
cu o singură schimbare de sens, la `push` (mai jos).

### Citire ieftină: `rev`, `?dupa=`, `ETag`

- **`rev`** (întreg, pe fiecare mesaj din `GET`, `fir/noi` și din fluxul de evenimente): crește când conținutul rândului se schimbă (mesaj nou, stare, Stop, editare pe loc,
  răspuns la întrebare, `are_detalii`). E în milisecunde de la epocă (13 cifre azi, sub 2^53), dar niciodată mai mic decât cel mai mare `rev` din fir + 1: rămâne crescător
  și când ceasul se dă înapoi. Schimbarea se vede dintr-o amprentă a rândului păstrată pe rând (`_h`, nu iese în API), deci nicio rută nu trebuie să-și amintească să-l pună.
  Amprenta se calculează doar pentru ultimele 200 de rânduri ale firului (fereastra din vedere e 100): un rând mai vechi nu mai poate intra în ea. Un rând care n-a mai fost scris
  de la v1.9 are `rev: 0` până la prima scriere a firului (atunci toate rândurile primesc câte un `rev`, în ordinea firului).
- **`GET /api/asistent` are în plus** `fir_rev` (cel mai mare `rev` din fir, 0 la un fir gol sau nescris încă de v1.9) și `fir_delta` (bool).
- **`GET /api/asistent?dupa=<rev>`** (întreg ≥ 0, până la 15 cifre, altfel 400): `fir` conține doar mesajele din cele 100 din vedere cu `rev` mai mare decât `dupa`, în ordinea firului,
  `fir_delta: true`. Restul vederii (`registru`, `veghe`, `masini`, `actiuni_in_asteptare`, `push`) rămâne complet. Cu `dupa` lipsă, `0` sau mai mare decât `fir_rev` (client dintr-un alt
  timp, de exemplu după o restaurare a bazei) răspunsul e complet și `fir_delta: false`. Clientul contopește după `id` (mesajul nou se adaugă, cel existent se înlocuiește), păstrează
  ultimele 100 în ordinea firului și reține `fir_rev` pentru cererea următoare. Un mesaj care iese din fereastra de 100 nu se anunță: clientul îl taie singur.
- **`ETag` slab** (`W/"<20 hex>"`) pe tot corpul **fără `acum`**, pe ambele forme (completă și delta), și `Cache-Control: private, no-cache`. Cu `If-None-Match` potrivit: **304**, fără corp, cu
  același `ETag`. Autentificarea se verifică înainte: fără token valid rămâne 401, indiferent de `If-None-Match`. Un browser (Torqa web) revalidează singur și primește corpul din cache la 304;
  pe Android (CapacitorHttp nu are cache HTTP) clientul trimite el `If-None-Match` și ține ultimul corp. La 304, `acum` din corpul ținut e vechi: ora serverului e în antetul `Date`.
  ETag-ul se schimbă și când se schimbă `vechime_min` (la minut) sau prezența unei mașini (la fiecare raportare, deci cel mult de câteva ori pe minut): nu există 304 pe o vedere „stricată”.
- **Forma cererii pentru un client de tip conducător** (urllib, fără cache HTTP): prima dată `GET /api/asistent`, apoi, în buclă, `GET /api/asistent?dupa=<fir_rev>` cu `If-None-Match: <ETag-ul ultimului
  răspuns la ACELAȘI URL>`; `304` = nimic nou; `200` = contopește `fir`, ia noul `fir_rev` și noul `ETag`. Pentru „există un mesaj nou al lui Ion?” rămâne mai ieftin `GET /api/asistent/fir/noi` (listă mică).
- `capabilitati` primește `delta` (formele `?dupa=`, `fir_rev`, `fir_delta`, `rev`) și `evenimente` (fluxul de mai jos).

### Un singur flux de evenimente: `GET /api/asistent/evenimente` (SSE)

Sesiune sau orice Bearer valid (dispozitiv, mașină); fără autentificare 401. Cursor: antetul `Last-Event-ID` (îl pune browserul la reconectare) sau `?dupa=<rev>` (prima conectare: `EventSource` nu
poate pune antete; `Last-Event-ID` are întâietate; invalid în query → 400, invalid în antet → ignorat); fără niciunul, doar ce se schimbă de acum. Răspuns `text/event-stream`, `Cache-Control: no-cache`,
`X-Accel-Buffering: no`. Se uită la fișiere din 0,5 în 0,5 secunde (doar `stat`; firul se recitește când se schimbă și, ca plasă de siguranță, la 10 s).

| bloc | când | `id:` | `data` |
|---|---|---|---|
| `retry: 2000` | la început | – | – |
| `event: conectat` | primul eveniment | – | `{"fir_rev": N}` |
| `event: resetare` | în loc de `conectat`, când cursorul clientului e din viitor (bază restaurată) | – | `{"fir_rev": N}`: clientul recitește tot cu `GET` |
| `event: mesaj` | un mesaj din ultimele 100 al firului, nou sau schimbat (stare, Stop, editare pe loc, răspuns la întrebare, `are_detalii`), în ordinea `rev` | `rev` | mesajul, ca în `GET /api/asistent` (upsert după `id`) |
| `event: live` | textul parțial al unui răspuns în lucru, câte unul la fiecare `seq` nou | – (nu strică `Last-Event-ID`) | `{id, text, unealta, gata, seq, la}`; la conectare se trimite starea curentă a celor în lucru, nu a celor deja terminate |
| `event: schimbat` | `registru.json` sau `actiuni.jsonl` s-a schimbat | – | `{"ce": "registru"}` sau `{"ce": "actiuni"}`: clientul recitește `GET` (cu ETag) |
| `: ping` | 15 s fără nimic | – | – |
| `event: ocupat` | fluxul nu se poate deschide: `{"motiv": "fara_fire"}` (serverul nu are fire) sau `{"motiv": "prea_multe"}` (8 fluxuri pe worker) | – | clientul îl închide și citește prin polling (`?dupa=` + ETag) |

Un flux se închide singur după 5 minute; browserul se reconectează cu `Last-Event-ID` și primește ce a ratat (mesajele schimbate de mai multe ori vin o singură dată, cu starea de acum).
Prezența mașinilor (`masini`) nu are eveniment: se schimbă cu timpul, nu cu scrieri, deci rămâne la citirea periodică. Orice schimbare ratată se prinde la citirea periodică (recomandat 60 s) cu
`GET /api/asistent?dupa=<fir_rev>`. Pe Android, unde CapacitorHttp nu face stream, Torqa rămâne pe polling cu `?dupa=` + `ETag` (sau pe un flux nativ, cu `HttpURLConnection`).

**Server.** Fluxul ține un fir al workerului cât durează, nu workerul întreg, deci cere un server cu fire. Cu workeri `sync` nu se deschide (`event: ocupat`, `fara_fire`) și serverul nu se blochează.
Unitatea systemd (în afara repo-ului) trebuie să pornească gunicorn cu `--worker-class gthread --threads 16` (rămân `--workers 2` și `--timeout 120`: la gthread timeout-ul nu se aplică duratei unei cereri;
verificat local cu `--timeout 3` și un flux ținut 9 s: niciun `WORKER TIMEOUT`). Cu 16 de fire pe worker, fluxurile iau cel mult 8 (`FLUXURI_EV_MAX`), restul rămân cererilor. La oprire (`SIGTERM`, deci la
fiecare deploy) fluxurile se închid singure în 0,5 s (`_urmareste_oprirea`: un handler înlănțuit peste cel al gunicorn); fără el, gunicorn ar aștepta `--graceful-timeout` (30 s implicit) cât e un flux
deschis. Măsurat local, oprirea cu un flux deschis: 30,0 s înainte, 1,1 s acum. **Fluxul vechi `live/flux` rămâne neschimbat** (un singur flux pe tot serverul, 60 s) pentru Torqa vechi; sub gthread el
ține doar un fir, nu un worker.

### Push în fundal

`POST /api/asistent/fir` (mesaj al asistentului cu `push`) nu mai așteaptă FCM. Verificările ieftine rămân în cerere, cu aceleași răspunsuri: `fcm_neconfigurat`, `fara_tokenuri`. Altfel mesajul intră într-o
coadă mărginită (50 pe worker) și un fir de fundal (câte unul pe proces) îl trimite cu aceeași funcție ca înainte (un apel FCM pe dispozitiv, plafon 10 s, fără reîncercări: ca înainte). Răspunsul **201**
spune `push: {"incercat": true, "trimise": <dispozitive în coadă>, "erori": [], "motiv": "in_coada"}`: **`trimise` numără destinatarii, nu confirmările**. (Un client care citea `trimise == 0` ca „n-a plecat
nicăieri”, ca rezerva Telegram a conducătorului, nu o declanșează din greșeală pe o trimitere în curs; rezultatul real se vede mai jos.) Coada plină: `incercat: false`, `erori: ["coada de push plina"]`.

Rezultatul trimiterii se scrie în `push-rezultate.json` (ultimele 20, drepturi 600) și apare în **`GET /api/asistent` → `push`**: `{"configurat": bool, "ultimele": [{msg_id, ts, incercat, trimise, erori, motiv}], "erori": [...]}`,
unde `erori` sunt erorile ultimelor 10 trimiteri (`...aaaaaa: HTTP 503`, `UNREGISTERED`). Un token `UNREGISTERED` se scoate din `push.json` ca înainte. Un mesaj rămas în coadă când workerul se oprește
(deploy, restart) se trimite în cele cel mult 8 s de la oprire; mai târziu se pierde doar notificarea: mesajul rămâne în fir.

### Limita de cereri pe identitate (operațional, nu face parte din contractul de rute)

Coșul de 60 de cereri pe minut al IP-ului s-a împărțit: tokenul de mașină (`PIF_API_TOKEN`: conducătorul, veghea, coada), tokenul de dispozitiv (Torqa) și sesiunea lui Ion au fiecare coșul lor, pe IP. Mașina are
10 × limita (600/minut, `PIF_RATE_LIMIT_MASINA`); cererile fără autentificare validă, inclusiv un Bearer greșit, rămân pe coșul anonim al IP-ului, în altă magazie. Plafonul de 30 de mesaje ale lui Ion pe oră nu s-a atins.

### Ce nu s-a făcut: scrierea firului

`fir.jsonl` rămâne un fișier rescris întreg sub blocarea globală (SQLite e etapa 4). Măsurat pe un fir de 500 de rânduri (490 KB): citirea 1,5 ms, rescrierea cu fsync 1,4 ms (2,5 ms cu `rev`),
`GET /api/asistent` 2,3 ms; un `PUT .../live` nu rescrie firul (scrie `live/<id>.json`; doar îl citește sub blocare, 1,5 ms). Nu aceste scrieri blochează serverul, ci workerii sync ținuți de flux
și de FCM; de aceea nu s-a atins formatul.

**Compatibilitate.** Un Torqa sau un conducător fără v1.9 ignoră `rev`, `fir_rev`, `fir_delta`, `delta`, `evenimente`, `push.ultimele` și `push.erori`; `ETag` și `Cache-Control` nu-l deranjează (un browser doar revalidează).
Singura schimbare de sens: `push.trimise` din răspunsul `POST /fir` (numără destinatarii în coadă) și `push.motiv: "in_coada"`; `push.erori` din POST e gol cât timp trimiterea nu s-a terminat. Un Torqa v1.9 pe un
dashboard fără v1.9 nu găsește `delta` / `evenimente` în `capabilitati` și rămâne pe citirea completă.

Rollback: `git revert` al commiturilor v1.9. Rândurile din `fir.jsonl` rămân cu `rev` și `_h` (câmpuri pe care un dashboard fără v1.9 le ignoră); `push-rezultate.json` se poate șterge. Fără schemă, fără migrare.

## v1.10 (2026-11-29, aditiv): brieful viu, cu carduri și „da” / „nu” pe propuneri

Etapa 3 din planul Torq („Proactivitatea”, `Knowledge/references/decizii/2026-11-29-torq-asistent-central.md`). Brieful de dimineață nu mai e un bloc de text: e 1–5
carduri pe care Torqa le arată sus pe pagina Torq (ce te așteaptă azi, ce a făcut asistentul de ieri, 1–3 propuneri). Fiecare propunere are „Da” și „Nu”: „Da” = conducătorul
o face, „Nu” = se ține minte și nu mai revine. Serverul doar stochează cardurile și răspunsurile; ce propune, ce ține minte și când face singur o propunere acceptată
de mai multe ori e treaba conducătorului (`tools/asistent/propuneri.py`, Knowledge). Fără schemă, fără migrare (firul rămâne `fir.jsonl`).

- **`carduri` pe mesajul `brief`** al asistentului (`POST /api/asistent/fir`, token de mașină): listă de 1–5 `{id, titlu, text, propunere?}`; pe orice alt `tip` → 400
  (`corpul.carduri: doar la brief`). `id`: 1–40 din `A-Za-z0-9_-`, unic în mesaj; `titlu`: 1–80; `text`: 1–400 (fără caractere de control; `\n` trece);
  `propunere`: lipsă sau `null` (cardul doar informează) sau `{actiune, descriere}`, `actiune` 1–40 din `a-z0-9_-` (felul propunerii, ex. `curata-inbox`), `descriere` 1–200
  (ce face asistentul dacă Ion zice da, la persoana I: „Arhivez știrile mai vechi de o lună”). Câmp necunoscut → 400 cu calea (`corpul.carduri[1].propunere.x`).
  Mesajul poartă în continuare `text` (brieful ca text simplu, pentru notificare și pentru un Torqa fără `carduri`) și `push: {prioritate: "silent"}`.
- **În `GET /api/asistent` și `fir/noi`**, fiecare mesaj are `carduri` (listă; `[]` la mesajele fără) și `card` (`null` în afară de răspunsurile lui Ion la un card, mai jos).
  Un card: `{id, titlu, text, propunere: {actiune, descriere} | null, raspuns: null | {valoare: "da"|"nu", ts, motiv: text|null, mesaj}}`; `mesaj` = id-ul mesajului lui Ion
  pus de răspuns. Un card cu `raspuns` se arată închis (răspunsul ales, fără butoane). `capabilitati` primește **`carduri`**: Torqa arată cardurile doar dacă îl găsește
  acolo și mesajul are `carduri` nevid; altfel rămâne pe `text`.
- **`POST /api/asistent/fir/<id>/carduri/<card_id>`** (`<id>` = mesajul `brief`): corp `{"raspuns": "da"|"nu", "motiv": "…"}`; `motiv` e opțional, doar la `nu`, 1–200 (omis sau `null`
  cât Ion n-a scris unul; un text gol sau doar spații → 400). Sesiune (cu CSRF), token de dispozitiv sau de mașină, fără autentificare 401. În **aceeași scriere** a firului se
  pun răspunsul pe card și un mesaj al lui Ion (`cine: ion`, `tip: mesaj`, `stare: nou`, `raspuns_la` = brief, `text` = `Da: <descriere>` / `Nu: <descriere> (<motiv>)`,
  `card: {mesaj, id, raspuns, actiune, descriere, motiv}`), exact ca la răspunsul la o întrebare cu opțiuni: conducătorul îl preia ca pe orice mesaj (la `da` face propunerea și răspunde în fir;
  la `nu` o ține minte și nu răspunde nimic). Mesajul apare în chat ca o replică a lui Ion și nu intră în cele 30 pe oră.
  Răspuns `201 {id, raspuns: {valoare, ts, motiv}}` (`id` = mesajul lui Ion). `404`: mesajul nu există, nu e al asistentului sau n-are cardul; `409`: cardul n-are `propunere`
  sau a primit deja celălalt răspuns; **același răspuns a doua oară** (dublu-tap): `200 {id, raspuns, repetat: true}`, fără scriere. Briefului cu răspuns nu i se aplică plafonul de 500 de rânduri
  în scrierea răspunsului (ca la întrebarea la care s-a răspuns). `rev` se mișcă pe brief și pe mesajul lui Ion, deci `?dupa=` și fluxul `evenimente` le aduc.

**Ce trebuie să randeze Torqa.** Sus pe Torq se arată brieful cel mai nou cu `carduri` nevid (`tip: brief`, cel mai mare `ts`), ca un șir de carduri: `titlu` (rând îngroșat), `text`, iar la cardul cu `propunere`
două butoane „Da” / „Nu” (la „Nu”, un câmp opțional „De ce?” trimis ca `motiv`; câmpul poate lipsi și nu blochează apăsarea). După răspuns (din `raspuns` al cardului, nu dintr-o stare locală: așa îl vede
și al doilea dispozitiv) cardul arată alegerea făcută și nimic altceva de apăsat. Briefului nu i se răspunde ca într-o conversație: nu are bulă de răspuns și nu cere „Undo”; rezultatul unui „Da” vine ca un răspuns obișnuit al asistentului
în fir, cu „Undo”-ul lui. Notificarea briefului e silențioasă (`silent`).

**Compatibilitate.** Un Torqa fără v1.10 ignoră `carduri` și `card` și arată `text`-ul briefului (aceleași puncte, ca înainte). Un dashboard fără v1.10 respinge `carduri` cu 400 (câmp necunoscut): `atentie.py` repetă imediat
postarea fără carduri (`CAMPURI_OPTIONALE_FIR`), deci brieful tot ajunge. Rollback: `git revert`; rândurile cu `carduri` și `card` rămân în `fir.jsonl` (câmpuri pe care un dashboard fără v1.10 le ignoră).

## v1.11 (2026-11-30, aditiv): resursele mașinii în prezență

Ion, 2026-11-29, noaptea: „o ierarhizare pentru unde să se facă joburile în funcție de resursele PC-ului … IONPC > job PC > server PC … automat să aleagă și să se
comute dacă trebuie, să urmărească și să intervină dacă trebuie” (`Knowledge/references/decizii/2026-11-29-torq-asistent-central.md` § „Unde rulează lucrările”). Coada
(`tools/coada_plasare.py`, Knowledge) are nevoie să știe cât de ocupată e fiecare mașină, nu doar dacă e pornită: prezența poartă acum și resursele ei.

- **`resurse` în `PUT /api/asistent/prezenta/<masina>`** (opțional, ca `claude` din v1.3; token de mașină sau sesiune, dispozitivul primește 403). Obiect cu grupurile de mai jos, **fiecare
  opțional sau `null`** (mașina care nu poate măsura un grup îl omite); un grup prezent are toate câmpurile lui:
  - `cpu` `{nuclee: 1–4096, utilizare_pct: întreg 0–100, incarcare_1m: număr ≥ 0 | null | lipsă}`: `utilizare_pct` = procentul de timp ocupat într-un eșantion de ~0,5 s,
    `incarcare_1m` = load average pe un minut (doar Linux);
  - `ram` `{total_mb, disponibil_mb}` (`disponibil_mb` ≤ `total_mb`; `MemAvailable` pe Linux, memoria fizică disponibilă pe Windows);
  - `swap` `{total_mb, folosit_mb}` (doar Linux; pe Windows lipsește: fișierul de paginare nu e un swap);
  - `grele` `{ocupate, total, emulator: bool}`: sloturile de lucrări grele ale IONPC (`~/Work/torqa-wt/heavy.sh`), cele ținute acum din total (1 cât rulează emulatorul);
  - `coada` `{ruleaza: 0–1000}`: lucrările cozii care rulează acum pe mașină;
  - `limita` `{atinsa: bool, pana_la: moment ISO cu fus | null}`: Claude a lovit limita de utilizare (textul din ultima sesiune, „You've hit your session limit · resets …”), până la resetare.
  Valorile în MB sunt întregi ≤ 16 777 216. Câmp necunoscut, tip greșit, valoare în afara intervalului sau un `disponibil_mb` mai mare decât `total_mb` → 400 cu calea (`corpul.resurse.ram.disponibil_mb`),
  iar starea veche rămâne. `resurse: null` sau lipsă = nimic nou; o raportare fără `resurse` șterge resursele de la raportarea dinainte (fiecare raportare înlocuiește rândul mașinii).
- **În `GET /api/asistent`**, `masini[]` primește `resurse` (aceeași formă, doar grupurile raportate, `incarcare_1m` mereu prezent la `cpu`) **numai cât mașina e online**: la una offline
  cheia lipsește, fiindcă valoarea veche ar minti (rămâne stocată în `prezenta.json`). La o mașină care n-a raportat niciodată resurse (client vechi) cheia lipsește, deci un Torqa sau un
  asistent fără v1.11 nu vede nicio schimbare. `capabilitati` primește **`resurse`**.
- **Cine le citește:** `coada.py` (`coada_plasare.alege`) pune o lucrare fără mașină fixă pe prima mașină liberă în ordinea IONPC, PC-ul de job, server; pragurile sunt în `tools/coada.json` § `plasare`.
  Mesajul de stare din Torq spune unde și de ce.

**Compatibilitate.** Un dashboard fără v1.11 respinge `resurse` cu 400 (câmp necunoscut): `tools/asistent/prezenta.py` (PC-uri) și `atentie.pune_prezenta` (server) repetă PUT-ul fără el, deci
prezența nu cade. Un client fără `resurse` pe un dashboard cu v1.11 merge ca înainte; coada tratează o mașină fără resurse ca „pornită și logată, fără date” (liberă, cu mențiunea în motiv).
Rollback: `git revert`; `resurse` rămâne în `prezenta.json` (câmp pe care un dashboard fără v1.11 îl ignoră la citire). Fără schemă, fără migrare.

## v1.12 (2026-11-30, aditiv): calculatorul lui Torq și „Take over"

*(v1.15 schimbă trei lucruri de mai jos: pif-dashboard nu mai pornește și nu mai oprește unitatea releului, `409 torq_lucreaza` a dispărut, `fir/noi` nu mai e gol cât ține preluarea; vezi „v1.15”. v1.18 a scos „Cardul înghețat” (cheia `browser` a mesajului). Restul rămâne valabil.)*

Torq lucrează într-un browser pe laptop-server (kitul `tools/browser-mcp`, Knowledge). Torqa îi arată ultimul cadru („Torq's computer"), iar când Torq cere logarea, Ion apasă
„Take over", scrie parola în browserul lui Torq direct de pe telefon și apasă „Give back". Contractul dintre piese: `Knowledge` (sesiunea P6 „computer", 2026-11-30); aici e doar partea
pif-dashboard, în `blueprints/calculator.py` (`asistent.py` doar se leagă de ea). pif-dashboard e poșta și casierul: **imaginea preluării nu trece niciodată pe aici**: telefonul vorbește
direct cu releul (`releu.py`, WebSocket pe `127.0.0.1:27707`, cale `/releu/calculator`); serverul nu are nicio rută care primește sau ține un cadru (un test pazește asta).

Pe disc, sub `CALC_DIR` = `PIF_CALCULATOR_DIR` (implicit `~/.local/state/asistent/calculator`, drepturi 700): `cadru.jpg` și `browser.json` (le scrie `proxy.py`, aici doar citite),
`preluare.json` (starea, atomic, 600), `bilet.json` (biletul, atomic, 600), `calculator.lock` (blocare fcntl: 2 workeri × 16 fire). Fără tabelă, fără migrare.

- **`GET /api/asistent/calculator`** → `{browser, preluare, permisiuni}`. `browser`: `{n, url, titlu, la, activ, urma}` sau `null` (fără `browser.json` valid, adică `n` întreg ≥ 0);
  `activ` = data fișierului `cadru.jpg` e sub 30 s; `urma` cel mult 12 linii `{la, text}`, cele noi la sfârșit; `url` doar `http(s)://` (altfel `null`), textele fără caractere de control
  și tăiate. `preluare`: `{stare: "oprit"}` sau `{stare: "pornire|activ", id: "p_…", origine, inceput, expira}`; `permisiuni`: `["browser", "files", "shell", "memory"]`.
  Sesiune sau orice Bearer valid, inclusiv conducătorul. `Cache-Control: private, no-store`.
- **`GET /api/asistent/calculator/cadru`** → `image/jpeg`, `ETag: "<n>"`, `Cache-Control: private, no-store`, 304 la `If-None-Match`, 404 fără cadru sau cu un fișier care nu începe ca JPEG.
- **`POST …/calculator/preluare`** `{origine?: "https://host[:port]"}` → 201 `{preluare: {…, stare: "pornire"}, bilet, releu: "/releu/calculator", bilet_expira}`. Biletul: `secrets.token_urlsafe(32)`
  (43 de caractere), valabil 60 s; pe disc stă **doar sha256-ul** (`bilet.json`: `{sha256, preluare_id, expira, folosit: false}`, 600, scriere atomică, `folosit` îl pune releul).
  `409 torq_lucreaza` cât un mesaj al lui Ion e `preluat` de sub 15 minute; `409 deja_activ`; `503 releu_indisponibil` dacă `systemctl --user start --no-block browser-preluare.service` pică
  (starea se întoarce pe `oprit`, biletul se șterge). Preluarea expiră la 15 minute de la început.
- **`POST …/calculator/preluare/bilet`** (fără corp) → 201, aceeași formă ca la `preluare`, bilet nou cât preluarea e `pornire|activ` (reconectare); biletul nou îl înlocuiește pe cel vechi. 409 `nu_e_preluare` altfel.
- **`POST …/calculator/predare`** `{motiv: "gata|renunt", origine?}` → 200 `{preluare: {stare: "oprit"}, mesaj}`. Oprește unitatea (`503 releu_indisponibil` dacă nu se poate; preluarea rămâne și cererea se
  poate repeta), apoi, în aceeași scriere cu starea: la `gata`, un mesaj al lui Ion (`tip: mesaj`, `stare: nou`, `via` din autentificare) cu textul „I logged in on emag.ro. Go on where you stopped.”
  (fără gazdă când nu se știe originea: „I logged in. Go on where you stopped.”) și `eveniment: {fel: "predare", origine, la, parola_neimpartita}`; Torqa desenează rândul discret din `eveniment`,
  nu din text. La `renunt`: `mesaj: null`, conducătorul nu e trezit. `parola_neimpartita` e `true` **doar cu `PIF_CALCULATOR_RELEU_VERIFICAT=1`** în mediul serverului (îl pune coordonatorul după ce releul a fost
  construit și probat; regula 4). Retrimitere: aceeași predare (același motiv) în 10 minute după prima dă 200 cu același răspuns și `repetat: true`, fără mesaj nou; altfel, fără preluare în curs, `409 nu_e_preluare`.
- **Expirarea**: la prima citire după 15 minute fără predare (`GET calculator`, `fir/noi`, orice rută de preluare) starea devine `oprit`, unitatea se oprește (încercare unică, eșecul se loghează) și
  apare **o singură dată** un mesaj `intrebare` al lui Torq, „You left my browser without giving it back. Shall I go on?”, cu opțiunile `go_on` („Go on”) și `not_now` („Not now”). Mesajul se scrie înaintea
  trecerii pe `oprit`, cu un marcaj intern pe preluare: o scriere picată la mijloc nu dublează întrebarea.
- **`GET /api/asistent/fir/noi`** întoarce `[]` cât preluarea e `pornire|activ`: conducătorul nu primește mesaje cât Ion tastează în browserul lui Torq; mesajele rămân în fir și ajung după predare sau expirare.
- **Cardul înghețat** *(scos în v1.18: serverul nu mai copiază cadrul și nu mai pune `browser` pe niciun mesaj; vezi „v1.18”)* (`POST /fir/<id>/stare` cu `gata|eroare`, doar la tranziția reală; o reîncercare nu rescrie): dacă `cadru.jpg` e mai nou decât `preluat_la` al mesajului (momentul în care conducătorul
  l-a preluat; fără el, `ts`), cadrul se copiază ca atașament (`a_<12 hex>.jpg`, ca la urcare, nu se șterge) și ultimul mesaj al lui Torq din tură (`ts` ≥ preluare, nu cel `lucreaza`) primește
  `browser: {cadru, url, titlu, urma: [cel mult 6]}`; fără un asemenea mesaj intră un mesaj `info` („My browser, as I left it.”, `raspuns_la` = mesajul lui Ion) care poartă doar `browser`. Cheile `browser` și
  `eveniment` apar în mesaj doar când există (celelalte mesaje își păstrează forma). `preluat_la` stă pe rândul mesajului lui Ion și nu iese în `GET`.
- **Acces**: toate rutele cer autentificare (401 altfel). `preluare`, `preluare/bilet` și `predare` refuză tokenul de mașină (`PIF_API_TOKEN`) cu **403** `doar_ion`, ca conducătorul să nu poată porni singur o preluare
  (regula 2); sesiunea (cu CSRF) și tokenul de dispozitiv trec. *(Din 2026-12-06 trece și tokenul de mașină, iar `doar_ion` nu mai există: telefonul lui Ion îl trimite; `2026-12-06-preluare-cu-tokenul-de-masina.md`.)* Erorile au forma depozitului `{"error": text}` plus `"eroare": <cod stabil>` (`torq_lucreaza`, `deja_activ`, `releu_indisponibil`, `nu_e_preluare`, `doar_ion`,
  `fara_cadru`, `corp_invalid`, `stocare`); fiecare cerere eșuată lasă un rând în log (metodă, cale, status, cod; niciodată corpul sau biletul).
- **Unitatea**: `calculator._unitate('start'|'stop')` rulează `systemctl --user <start|stop> --no-block browser-preluare.service`, fără shell, cu plafon de 10 s, cu mediul redus la `PATH`, `XDG_RUNTIME_DIR=/run/user/<uid>` și
  `DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/<uid>/bus` (procesul gunicorn nu are sesiune de login). Testele o înlocuiesc; nicio probă nu cheamă systemctl.

**Compatibilitate.** Pur aditiv: rute noi, `calculator` în `capabilitati` (Torqa arată „Torq's computer" doar dacă îl găsește acolo), `browser`/`eveniment` doar pe mesajele care le au (`browser` a plecat în v1.18). Un Torqa fără v1.12
ignoră cheile noi și arată mesajele obișnuite (cardul înghețat fără `browser` e un mesaj `info` cu text; predarea e un mesaj al lui Ion cu text). Singura schimbare de comportament pentru conducător: `fir/noi` e gol cât
Ion are browserul, și doar atunci.
**Rollback.** `git revert` al commiturilor v1.12 (sau scos `calculator_bp` din `app.py`). `CALC_DIR` se poate șterge; `preluat_la`, `browser`, `eveniment` și `calculator_preluare` rămân pe rândurile din fir (câmpuri pe care
un dashboard fără v1.12 le ignoră). Fără schemă, fără migrare.

**Pe server (de pus de coordonator).** `PIF_CALCULATOR_DIR` (dacă nu e implicitul; același director îl scriu `proxy.py` și `releu.py`, același utilizator, deci și `browser-preluare.service` rulează ca utilizatorul serverului);
`PIF_CALCULATOR_RELEU_VERIFICAT` **nelăsat setat** până după proba releului. Procesul gunicorn are nevoie de `/run/user/<uid>/bus` (utilizatorul trebuie să aibă `loginctl enable-linger` sau o sesiune) și de
voie de scriere în `CALC_DIR`. Neverificat pe server.

**Take over e oprit implicit (2026-11-30, după recenzia de securitate).** Un proces cu uid-ul lui Torq își poate face singur biletul, poate
redeschide pipe-ul CDP al Brave-ului prin `/proc` și poate schimba releul, iar poarta conducătorului nu oprește o tură deja pornită sau cozile
paralele. Până când releul, Brave-ul lui și biletul rulează sub alt uid, `POST …/preluare` și `…/preluare/bilet` răspund 503 `preluare_oprita`,
iar `capabilitati` nu spune `preluare`, deci Torqa nu arată Take over. Cu `PIF_CALCULATOR_PRELUARE=1` rutele pornesc și `capabilitati` primește
`preluare`. Ion, tot pe 2026-11-30, a ales să nu separe uid-ul: „nu trebuie să super-reglezi browserul sau pe Torq, lasă-l cu drepturi și
permisiuni depline, voi fi atent în folosirea lui”. Codul rămâne oprit implicit; la publicare variabila se pune în `/etc/pif-dashboard.env` (decizia coordonatorului pe citatul lui Ion, 2026-11-30)
după proba releului (Knowledge, `tools/browser-mcp/README.md` § Deploy al releului), iar limita rămasă (un Torq care caută anume să ocolească
releul) e acceptată de Ion. Torqa nu mai citește `parola_neimpartita` și nu mai arată „Password not shared with Torq”, deci `PIF_CALCULATOR_RELEU_VERIFICAT` nu se pune. Citirea (`GET …/calculator`, `…/cadru`) și cardul înghețat merg oricum. Originea primită trebuie să fie un site public: un IP,
`localhost`, un nume fără domeniu sau o rețea locală (`.local`, `.internal`, `.lan`, `.home.arpa`) dau 400 `corp_invalid`.

## v1.13 (2026-12-01, aditiv): fișiere în fir, în ambele sensuri

Ion vrea ca asistentul să-i trimită în fir Excel, Word, PowerPoint, Markdown, PDF, CSV, text și imagini, iar el să atașeze aceleași tipuri. Pornește de la v1.7 („3. Atașamente”), care rămâne
valabil în tot ce nu schimbă textul de mai jos. Contractul scris înaintea codului (2026-12-01) are șase secțiuni; aici sunt cele ale serverului (1–4), iar 5 (Torqa) și 6 (conducătorul,
unealta `ataseaza`) stau în repo-urile lor. Fără schemă și fără migrare: atașamentele stau deja pe rândul din fir, iar `fisiere` se calculează la citire din `<id>.json`.

**1. Tipurile (`POST /api/asistent/atasamente`).** Tipul se hotărăște tot după octeți; numele contează doar la textele simple.

| tip | MIME servit (și pus în `tip`) | ext | cum se recunoaște |
|---|---|---|---|
| JPEG / PNG / WebP / PDF | ca în v1.7 | jpg / png / webp / pdf | ca în v1.7 |
| GIF | `image/gif` | gif | `GIF87a` sau `GIF89a` |
| Excel | `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet` | xlsx | ZIP (`PK\x03\x04`) care se deschide cu `zipfile`, cu `[Content_Types].xml` și `xl/workbook.xml` |
| Word | `application/vnd.openxmlformats-officedocument.wordprocessingml.document` | docx | ZIP cu `[Content_Types].xml` și `word/document.xml` |
| PowerPoint | `application/vnd.openxmlformats-officedocument.presentationml.presentation` | pptx | ZIP cu `[Content_Types].xml` și `ppt/presentation.xml` |
| Markdown | `text/markdown; charset=utf-8` | md | nume `.md` / `.markdown` și UTF-8 valid (BOM permis), fără NUL |
| CSV | `text/csv; charset=utf-8` | csv | nume `.csv` și UTF-8 valid fără NUL |
| text | `text/plain; charset=utf-8` | txt | orice alt nume (sau fără nume) și UTF-8 valid fără NUL |

- **415** pentru: un ZIP care nu e niciunul din cele trei (inclusiv fără `[Content_Types].xml` sau care nu se deschide), `.xlsm` / `.docm` / `.pptm` (un membru `*/vbaProject.bin` sau un tip de conținut `macroEnabled` în
  `[Content_Types].xml`), formatele vechi (`.xls`, `.doc`, `.ppt`, OLE; au NUL), executabile (au NUL), UTF-8 invalid, NUL în text, HTML și SVG. Nu se extrage nimic din arhivă: se citesc lista membrilor și
  `[Content_Types].xml` (cel mult 1 MB).
- Filtrul pe tipul declarat de client se lărgește: în plus față de v1.7, `image/gif`, cele trei MIME Office, `application/zip`, `application/x-zip-compressed`, `application/vnd.ms-excel` (Windows declară așa un `.csv`),
  `text/plain`, `text/markdown`, `text/x-markdown`, `text/csv`. Orice alt tip declarat (`text/html`, `image/svg+xml`, `application/json`, …) rămâne 415, chiar cu octeți buni. Decizia rămâne la octeți.
- Mărimea (10 MB), limita de 20 de încărcări pe oră, 413 / 400 / 429 / 500 rămân ca în v1.7. Numărătoarea pe oră numără doar fișierele de date (`_RE_FISIER_ATASAMENT`), nu `.json`-urile.
- **Numele se păstrează.** Câmpul de formular opțional `nume` sau, fără el (sau gol), numele fișierului din multipart. Se curăță: doar numele de bază (fără cale, cu `/` și `\`), fără caractere de control sau de direcție
  (aceleași ca la `link`) și fără `/ \ : * ? " < > |`, fără spații și puncte la capete; extensia veche (1–5 caractere ASCII alfanumerice) se înlocuiește cu cea a tipului din octeți (`Montaj.xlsx`; un `poza.png`
  care e JPEG devine `poza.jpg`); cel mult **120 de caractere cu tot cu extensie**. Gol după curățare: `<id>.<ext>`.
- Lângă fișier se scrie atomic `atasamente/<id>.json` = `{"nume", "tip", "marime", "sha256", "ts"}` (600), **înaintea** fișierului de date (un cititor care găsește fișierul găsește și numele); dacă scrierea
  fișierului pică, `.json`-ul se scoate și cererea dă 500. Un `.json` fără fișier de date nu e un atașament (404, nu intră în `atasamente`). Un atașament vechi fără `.json` (v1.7, cadrele înghețate din v1.12) are
  `nume = "<id>.<ext>"`, iar `sha256` se calculează din fișier la cerere (`/info`).
- **201** `{"id", "tip", "marime", "nume", "sha256"}` (aditiv față de v1.7). Retrimiterea tot dublează.

**2. Descărcarea (`GET /api/asistent/atasamente/<id>`).** Ca în v1.7, plus `Content-Disposition: inline; filename*=UTF-8''<nume url-encodat>` pentru imagini, PDF și texte și `attachment; filename*=…` pentru
xlsx / docx / pptx; `?descarca=1` forțează `attachment` pentru orice tip (orice altă valoare a parametrului: ca fără el). Octeții serviți sunt exact cei urcați (sha256 identic), textele nu se re-codează;
`ETag`, `If-None-Match` (304) și `Range` merg ca la v1.7. `GET /api/asistent/atasamente/<id>/info` (sesiune sau orice Bearer) → 200 `{"id", "nume", "tip", "marime", "sha256"}`; 404 ca la GET.

**3. Mesajele.**
- **Mesajul asistentului primește `atasamente`:** `POST /api/asistent/fir` cu `cine: asistent` (token de mașină) acceptă 1–4 id-uri unice cu fișier pe disc, aceleași reguli și aceleași erori 400 cu calea
  (`corpul.atasamente[1]: atasament necunoscut`) ca la mesajul lui Ion, la orice `tip` de mesaj; fără nicio scriere în fir la eroare. Se stochează doar când există (ca `carduri`), deci mesajele fără atașamente își
  păstrează rândul. Mesajul lui Ion: neschimbat (primește și tipurile noi). Sesiunea și tokenul de dispozitiv rămân fără voie să scrie ca asistent (403).
- **`fisiere`** pe fiecare mesaj din `GET /api/asistent`, `fir/noi`, `?dupa=` și fluxul SSE (toate trec prin `_mesaj`): `[{"id", "nume", "tip", "marime"}]`, câte unul pentru fiecare id din `atasamente` care are fișier
  pe disc, în aceeași ordine (`[]` când nu are; un id fără fișier se sare). `atasamente` (lista de id-uri) rămâne neschimbată, pentru clienții vechi. Costul: o căutare de fișier și o citire de `.json` per atașament.
- `capabilitati` primește `"fisiere"` (după `calculator`, înaintea lui `preluare` când e permis). Clientul arată fișierele altele decât pozele și PDF-urile și le oferă la atașare, iar conducătorul trimite `atasamente`
  pe mesajul asistentului, doar când cheia e în listă.

**4. Compatibilitate și rollback.** Aditiv, fără schemă nouă. Un Torqa vechi ignoră `fisiere` și vede pe mesajul asistentului doar ce știa (`atasamente`, dacă le randa). Un Torqa v1.13 pe un dashboard fără v1.13 nu
găsește `fisiere` în `capabilitati` și rămâne la poze și PDF. Rollback: `git revert`; `.json`-urile și fișierele noi (`.xlsx`, `.md`, …) rămân pe disc fără efect (un dashboard vechi nu le servește: `_gaseste_atasament` nu
cunoaște extensiile noi), iar un mesaj cu `atasamente` pe rândul asistentului nu se validează la citire.

**Alegeri unde contractul tace sau se bate cap în cap** (verificate cu teste în `teste/test_asistent.py`, clasa `FisiereV113`):
- `tip` (în 201, `fisiere`, `/info`, `<id>.json`) e exact tipul servit, deci la texte poartă `; charset=utf-8` (`text/markdown; charset=utf-8`); clientul care vrea tipul curat îl taie la `;`.
- „SVG, HTML, executabile → 415” stă lângă „orice alt nume → text”: un text care începe ca HTML sau SVG (`<!doctype html`, `<html`, `<head`, `<body`, `<script`, `<svg`, `<?xml` cu `<svg`) sau al cărui nume are o
  extensie din lista refuzată (`html`, `htm`, `xhtml`, `shtml`, `svg`, `svgz`, `exe`, `dll`, `msi`, `com`, `scr`, `bat`, `cmd`, `ps1`, `vbs`, `jar`, `apk`) dă 415, deși ar fi UTF-8 valid. Alte scripturi (`.sh`, `.js`, `.py`)
  intră ca text simplu și se servesc `text/plain`, cu `nosniff`.
- Antetul `Content-Disposition` nu are rezerva `filename="<nume ASCII>"` (contractul o lasă opțională): toate browserele și clientul Android citesc `filename*`.
- Cadrul înghețat din v1.12 (`_ataseaza_cadru_inghetat`, scos în v1.18) se scria ca până acum, `a_<id>.jpg` fără `.json`; cele deja scrise se găsesc, se servesc cu numele `<id>.jpg` și intră în numărătoarea pe oră ca până acum.

Rollback: `git revert` al commitului v1.13. Fără schemă, fără migrare.

## v1.14 (2026-12-05, aditiv): un singur chat, fiecare mesaj cu locul lui (`loc`)

Ion, 2026-12-05: **„Da, chat unic”.** Firul lui Torq din Torqa devine un chat minimalist. Până acum fiecare mesaj ajungea în chat: în ultimele 8 zile, **310 din 499** de mesaje din fir erau
ieșire de sistem (151 `info`, 73 `lucreaza`, 62 `rezultat`, 24 `alerta`). De acum fiecare mesaj are un LOC, hotărât de server, iar Torqa desenează în chat doar mesajele `chat`; restul merg în alte file.
Torq păstrează un singur context: `loc` spune doar UNDE se arată un mesaj, nu cui aparține. Canalele (fire pe proiect, filtru în client) le scoate Torqa; serverul nu le-a avut niciodată.
Numărul: contractul scris de coordonator îl numea v1.13, dar v1.13 era deja luat (fișierele în fir); `loc` e v1.14. Torqa detectează serverul doar prin capabilitatea `loc`, deci numărul e documentație.
Codul: `blueprints/asistent_loc.py` (regulile, o singură dată), `blueprints/asistent_fir.py` (la scriere, plafonul), `blueprints/asistent.py` (câmpul, filtrul, capabilitatea), `database.py` (schema v50).

**1. Locurile.**

| `loc` | unde se arată | ce intră |
|---|---|---|
| `chat` | chatul | conversația: mesajele lui Ion, răspunsurile, întrebările, brieful, rezultatele cerute de Ion |
| `lucru` | tabul Work | liniile de progres ale unei lucrări (`lucreaza`, `asteapta`), „Lucrarea … e terminată/oprită/eșuată. „Continuă” o reia…”, „Am reluat lucrarea…”, „Am mutat taskul pe Server…” |
| `activitate` | System › Activity, listă liniștită, fără insemn | rezultate pe care nu le-a cerut nimeni în chat (joburi de noapte, muncă autonomă, „Noaptea trecută: …”), orice alt `info` fără legături |
| `sistem` | System › Needs you | ce cere atenția lui Ion: orice `alerta`, „Claude e delogat pe X”, limita de utilizare atinsă, rezerva („rezerva”) pornită/oprită, schimbări ale regulilor de bază cu Undo |
| `idei` | tabul Ideas | „Lotul de idei e publicat: Torqa …”, „Livrarea lotului de idei s-a oprit…” |

**2. Regulile** (serverul le aplică la fiecare scriere, când corpul nu are `loc`; prima care se potrivește câștigă):
1. `cine == 'ion'` → `chat`.
2. `tip == 'brief'` → `chat`.
3. `tip == 'alerta'` → `sistem`.
4. `raspuns_la` arată un mesaj P care există în fir:
   - P în `chat`: `lucreaza` și `asteapta` → `lucru`; `info` CU `task_id` → `lucru`; orice altceva (`raspuns`, `intrebare`, `rezultat`, `info` fără `task_id`) → `chat`;
   - P în alt loc: mesajul ia locul lui P.
5. Fără `raspuns_la` utilizabil (lipsește sau arată un mesaj care nu mai e în fir), dar cu `task_id`: se caută cel mai vechi mesaj anterior cu același `task_id`. Lucrarea e „cerută” dacă mesajul acela
   (sau mesajul la care el răspunde) e în `chat`. Cerută: `rezultat` → `chat`, orice altceva → `lucru`. Necerută (sau fără mesaj anterior): `rezultat` → `activitate`, orice altceva → `lucru`.
   (Mesajul lui Ion poartă `task_id` de când conducătorul îl trece pe `preluat`, deci rezultatul unei lucrări începute de Ion ajunge în chat.)
6. `tip == 'rezultat'` → `activitate`.
7. `lucreaza` sau `asteapta` → `lucru`.
8. `info` → `activitate`.
9. orice altceva (`raspuns`, `intrebare` fără legături) → `chat`.

**3. `loc` explicit.** Mesajul asistentului (token de mașină) poate trimite `loc` în corp: una din cele 5 valori, altfel 400 `corpul.loc: una din chat|lucru|activitate|sistem|idei`, fără nicio scriere. Câștigă în fața regulilor;
`null` = ca și cum n-ar fi trimis. Câmpul e acceptat și de la Ion (sesiune, token de dispozitiv sau de mașină cu `cine: ion`), dar valoarea lui se ignoră, oricare ar fi: mesajul lui Ion e mereu `chat` (nu se respinge). Mesajele pe care
le scrie serverul trec prin aceleași reguli: întrebarea de la expirarea preluării și linia „I logged in…” sunt `chat`; cardul înghețat al browserului (`info`, v1.12; scos în v1.18) se scria cu `loc: chat` explicit. Regula se aplică în magazia firului
(`Tranzactie.adauga`), deci și importul din `fir.jsonl` și transcrierea vocală (v1.8) o primesc. `PUT /api/asistent/fir/<id>`, `.../detalii`, `.../stare`, răspunsul la întrebare și Stop nu schimbă `loc`.

**4. Citirea.** Fiecare mesaj din `GET /api/asistent` (tot firul, `?dupa=`), `fir/noi` și fluxul SSE poartă `loc`. `GET /api/asistent?loc=chat,lucru` (listă separată prin virgulă; spațiile se taie, duplicatele se ignoră; o valoare
necunoscută sau un element gol → 400): `fir` conține doar mesajele acelor locuri, ultimele 100 DINTRE ELE (nu ultimele 100 din tot firul, apoi filtrate), apoi, la `?dupa=`, cele cu `rev` mai mare. `fir_rev` rămâne cel al întregului fir (clientul
cu filtru nu pierde nimic dacă schimbă filtrul). Fără parametru: tot firul, ca până acum. `capabilitati` primește `"loc"` (după `fisiere`, înaintea lui `preluare` când e permis).

**5. Plafonul, pe fiecare loc.** Până acum firul ținea 500 de rânduri în total. Acum: `chat` 500, fiecare alt loc 300, cele mai vechi cad primele; un loc plin nu scoate mesaje din alt loc. Protecțiile rămân cum erau, pe fiecare loc: cad întâi mesajele terminate; nu cad
mesajele lui Ion `nou`/`preluat`, întrebările fără răspuns (`deschisa`) și întrebarea la care s-a răspuns chiar acum; abia când tot locul e muncă deschisă cade cel mai vechi (ca înainte). Mesajul abia scris nu cade niciodată.

**6. Push.** Neschimbat: serverul n-a avut niciodată valori implicite de push pe `tip`; un mesaj pleacă în notificare doar când corpul are `push` (`{prioritate}`), indiferent de `loc`. Deci `lucru`, `activitate` și `idei` nu trimit niciodată fără `push` explicit,
iar `sistem` și `chat` se poartă cum se purtau (tot la cerere). Alegerea de a cere push pe un mesaj rămâne a conducătorului. Mesajele lui Ion și cele scrise de server nu trimit push.

**7. Schema v50 și mesajele vechi.** `asistent_fir.loc TEXT` (la capătul tabelei, NULL-abilă) și `idx_asistent_fir_loc (loc, pos)`; `loc` stă și în documentul din `rand`. Migrarea v49→v50 (și self-heal-ul de la pornire, și magazia firului când baza e înlocuită
cu `db-upload`) adaugă coloana și completează o singură dată fiecare rând fără `loc`, în ordinea firului (`pos`), cu aceleași reguli (un mesaj nou vede în reguli rândurile dinaintea lui, inclusiv cele completate acum). Idempotent: un rând care are deja
`loc` nu se atinge (dar intră în context); un document care are `loc` și coloană goală își pune doar coloana; un document ilizibil primește `chat` doar în coloană. Rândurile completate primesc `rev` nou, în ordinea firului, ca un client cu `?dupa=` să
afle `loc` și pe mesajele vechi. Pe o bază fără rânduri nu face nimic.
Pe un fir cu doar tipurile din brief (60 Ion, 100 `raspuns`, 20 `intrebare`, 9 `brief`, 151 `info`, 73 `lucreaza`, 62 `rezultat`, 24 `alerta`, fără legături `raspuns_la`/`task_id`) completarea dă `chat` 189, `activitate` 213, `lucru` 73, `sistem` 24 (fixtură
sintetică; legăturile reale mută o parte din `info`, `lucreaza` și `rezultat` spre `lucru` sau `chat`).

**8. Alegeri unde contractul tace.**
- Un `asteapta` sau o `intrebare` cu `task_id` și fără `raspuns_la` merge în `lucru` (regula 5: „orice altceva decât `rezultat`”), chiar dacă așteaptă răspunsul lui Ion; un `asteapta` fără nicio legătură (regula 7) la fel. Clientul care vrea să arate întrebările deschise
  oriunde se află le poate cere cu `?loc=` pe toate locurile și le recunoaște după `optiuni` fără `raspuns`.
- Căutarea celui mai vechi mesaj cu `task_id` scanează firul (`json_extract`, fără coloană): 0,18 ms pe un fir de 1500 de rânduri (măsurat), deci fără index nou.
- Un `loc` din document care nu e una din cele 5 valori (nu se poate ajunge aici prin rute) se hotărăște din nou, ca la un mesaj nou.

**9. Compatibilitate și rollback.** Aditiv pentru APK-ul instalat: un Torqa vechi ignoră `loc` și vede tot firul ca înainte (`?loc=` e opțional). Singura schimbare vizibilă fără clientul nou e plafonul: un fir poate ține acum, în total, până la 1 700 de rânduri
(500 + 4 × 300) în loc de 500, iar `GET` dă tot ultimele 100 din tot firul. Rollback: `git revert`; coloana `loc` și `loc`-ul din documente rămân neutilizate, iar codul vechi (`INSERT` fără `loc`) merge pe tabela nouă; un `db-upload` al unei baze v49 peste cod v50 își
primește coloana și completarea la pornire.

## v1.15 (2026-12-05, aditiv în forma răspunsurilor, schimbă comportamentul Take over): un singur browser, comun cu Ion

Ion, 2026-12-05: browserul lui Torq se reface ca UN browser pe care îl folosesc Torq și Ion pe rând, în aceleași file, cu aceleași cookie-uri și cu Bitwarden, pornit la nevoie și oprit singur
după 10 minute fără folosire (Knowledge, `tools/browser-mcp/README.md` § Browserul comun; decizia lui Torq/Ion, `references/decizii/2026-12-05-chat-unic-browser-comun.md`, scrisă de sesiunea
principală). Cât lucrează Torq, browserul e pornit de proxy-ul lui; când Ion apasă „Take over”, îl pornește releul dacă lipsește. Numărul: v1.14 e `loc`; aici v1.15 (documentație, Torqa nu detectează
serverul după număr). Codul: `blueprints/calculator.py`, `blueprints/asistent.py` (`fir/noi`), `blueprints/asistent_fir.py`.

Ce se schimbă pentru pif-dashboard, adică ce nu mai face:
- **Nu mai pornește și nu mai oprește nicio unitate.** `systemctl --user start|stop browser-preluare.service` (v1.12) a dispărut; `calculator._unitate`, `EroareUnitate`, `UNITATE` și `TIMP_SYSTEMCTL_S`
  nu mai există, iar modulul nu mai importă `subprocess`. Releul (`browser-releu.service`) stă mereu pornit pe `127.0.0.1:27707`, iar browserul pornește și se oprește singur. Unitatea veche
  `browser-preluare.service` rămâne pe server o vreme, ca adaptor care nu face nimic, cât timp rulează acest dashboard vechi; se scoate după deploy (§ Pe server).
- **`409 torq_lucreaza` a dispărut.** Preluarea nu mai așteaptă sfârșitul turei: Ion preia browserul, nu conducătorul. Cât ține preluarea, uneltele browserului ale lui Torq primesc 503 „take over mode” de la proxy,
  iar Torq așteaptă sau îl întreabă pe Ion; turele, cozile și bătaia merg ca de obicei.
- **`GET /api/asistent/fir/noi` nu mai întoarce `[]` cât ține preluarea** (v1.12-v1.14 o făcea). Ruta aplică în continuare expirarea unei preluări uitate (`calculator.aplica_expirarea`), ca până acum.
  `calculator.preluare_activa` și `asistent_fir.preluate_ion` au plecat odată cu poarta.

Ce se adaugă:
- **`releu_gata`** (boolean) în răspunsurile `POST …/preluare` și `POST …/preluare/bilet` (201): serverul a deschis o conexiune pe loopback la releu (`127.0.0.1:27707`, `PIF_RELEU_PORT`, 0,5 s) și el a primit-o. La
  `preluare`, un releu care nu ascultă dă `503 releu_indisponibil` (nimic nu se scrie: nicio stare, niciun bilet), ca pe vremea unității care nu pornea; la `preluare/bilet` (reconectare) răspunsul rămâne 201 cu `releu_gata: false`,
  ca telefonul să încerce și să primească eroarea releului. Browserul nu se verifică aici: releul îl pornește la primul bilet bun și răspunde `eroare browser` dacă nu poate. `GET calculator` nu se schimbă (nu deschide conexiuni la fiecare citire).
- **Linia „m-am logat” doar dacă Ion a văzut browserul.** `releu.py` scrie `CALC_DIR/releu.json` (`{preluare_id, stare: conectat|incheiat, cadre, la}`, 600, atomic) lângă `bilet.json`; `cadre` e numărul de
  cadre JPEG livrate telefonului în preluarea aceea. `POST …/predare` cu `motiv: gata` scrie mesajul lui Ion (`eveniment {fel: predare, …}`) și trezește conducătorul **doar dacă** `releu.json` are același
  `preluare_id` și `cadre` ≥ 1; altfel `gata` se poartă ca `renunt`: preluarea se închide, `mesaj: null`, conducătorul nu e trezit (Ion n-a văzut nimic, n-are ce să fi făcut). Un fișier lipsă, ilizibil, cu alt
  `preluare_id` sau cu `cadre` nenumeric înseamnă 0. Releul vede `preluare.json` trecut pe `oprit` în cel mult o secundă și închide clientul cu 1001, deci predarea nu mai așteaptă oprirea unei unități.

Neschimbat: regula tokenului (tokenul de mașină primește 403 `doar_ion` pe cele trei rute de scriere; sesiunea cu CSRF și tokenul de dispozitiv trec; *scoasă pe 2026-12-06, `2026-12-06-preluare-cu-tokenul-de-masina.md`*), biletul (43 de caractere, 60 s, doar sha256 pe disc),
expirarea la 15 minute cu o singură întrebare a lui Torq, `PIF_CALCULATOR_PRELUARE=1` ca întrerupător (rutele dau 503 `preluare_oprita` și `capabilitati` fără `preluare` cât lipsește),
`PIF_CALCULATOR_RELEU_VERIFICAT` nelăsat setat, regula 1 (serverul nu primește și nu ține cadre de preluare).

**Compatibilitate.** Un Torqa fără v1.15 ignoră `releu_gata`. Un dashboard v1.15 cu un kit vechi pe server (releul pornit de unitatea `browser-preluare.service`, nu mereu) răspunde 503 `releu_indisponibil` la Take over: de aceea
întâi kitul, apoi dashboard-ul (§ Pe server). Un kit nou cu un dashboard vechi merge: dashboard-ul vechi pornește adaptorul fără efect, releul mereu pornit primește biletul, dar linia „m-am logat” se scrie fără verificarea cadrelor
și `fir/noi` rămâne gol cât ține preluarea (comportamentul vechi).

**Rollback.** `git revert` al commitului v1.15 din pif-dashboard și `sudo systemctl restart pif-dashboard`; kitul nou rămâne (adaptorul `browser-preluare.service` există încă cât nu e scos). `releu.json` se poate șterge.

**Pe server (de pus de coordonator, după ce kitul browserului comun e instalat și probat).** 1. `ssh laptop-server 'systemctl --user is-active browser-releu.service browser-mcp.service browser-mcp-proxy.service'` (toate `active`) și
`ss -ltn "sport = :27707"` (doar `127.0.0.1`). 2. Deploy pif-dashboard pe calea lui obișnuită, apoi `sudo systemctl restart pif-dashboard`. 3. `PIF_CALCULATOR_PRELUARE=1` rămâne în `/etc/pif-dashboard.env`; `PIF_RELEU_PORT` nu se pune (implicit 27707).
4. Din Torqa: Take over pe un site de probă, cel puțin o apăsare, Give back: în fir apare linia „I logged in”; apoi un Take over închis fără ca telefonul să se lege dă `mesaj: null`. 5. Se scoate adaptorul
(`systemctl --user disable --now browser-preluare.service`, ștergerea fișierului unității și `daemon-reload`) și, în kit, `browser-preluare.service` din `systemd/` și din `browser-mcp.sh`. Neverificat pe server.

## v1.16 (2026-12-05, aditiv): setările lui Torq (`GET` și `PUT /api/asistent/setari`)

Settings › Torq (decizia Knowledge `references/decizii/2026-12-05-torq-definitiv.md`, principiul 7: fără interfață moartă) are două setări cu cititor real. Stau în `app_settings`
(tabela există, fără schemă și fără migrare), cheile `asistent_reguli` și `asistent_liniste`.

- `GET /api/asistent/setari` → `200 {"reguli": "fara"|"intreaba"|"lasa"|"niciodata", "liniste": "22:00-07:30" | ""}`. `""` înseamnă orele de liniște oprite.
- `PUT /api/asistent/setari` cu unul sau ambele câmpuri (`{"reguli": "lasa"}`, `{"liniste": "23:00-06:30"}`, `{"liniste": ""}`); ce lipsește rămâne. `200` cu starea întreagă, ca la `GET`.
  `400 {"error": ...}` la corp gol, câmp necunoscut, `reguli` în afara celor patru valori sau `liniste` care nu e `HH:MM-HH:MM` (început diferit de sfârșit, ore 0-23, minute 0-59) sau `""`.
- Autentificare ca la restul rutelor asistentului pe care le citește Torqa: sesiune (cu CSRF la `PUT`) sau orice Bearer valid, inclusiv dispozitivul (telefonul își schimbă singur setările).
- Implicit: `reguli` = `intreaba`; `liniste` = `ASISTENT_LINISTE` din mediu, altfel `22:00-07:30`. Valoarea stocată bate mediul (inclusiv `""`); fără rând stocat rămâne mediul.
- Cititorii: `prioritate_cu_liniste` (push-ul `normal` pleacă `silent` în interval) citește valoarea stocată la fiecare notificare; nivelul `reguli` îl citește conducătorul din Knowledge
  (`tools/asistent/reguli.py`) la începutul fiecărei ture și îl pune într-un rând de context. Nicio altă citire.
- `capabilitati`: `setari`. Un Torqa fără capabilitatea ascunde Rules și Quiet hours.

Rollback: `git revert`; rândurile din `app_settings` rămân inofensive.

## v1.17 (2026-12-05, aditiv): pașii unei lucrări în curs (`pasi`, `pasi_total` pe `lucreaza`)

Linia de lucru din chat (decizia Knowledge, „Linia de lucru”) arată pașii cât lucrarea încă rulează, nu doar la rezultat.

- Mesajul `lucreaza` poate purta `pasi` (aceeași formă și validare ca la `raspuns`: cel mult 30 de `{unealta, eticheta}`) și `pasi_total` (întreg 1-1000, doar la `lucreaza`; 400 în rest). `durata_s` rămâne la `raspuns|info|rezultat` (400 la `lucreaza`).
- `PUT /api/asistent/fir/<id>` (editarea pe loc a lui `lucreaza`) primește, pe lângă `text` și `titlu`, `pasi` (lipsă = rămân cei de pe disc, `[]` îi golește) și `pasi_total` (lipsă = rămâne, `null` îl șterge). Un `PUT` cu aceleași valori nu rescrie firul.
- `GET` și `fir/noi` pun `pasi_total` pe mesaj doar când există (cheia lipsește în rest, ca `browser`); `pasi` rămâne mereu prezent (`[]` când lipsesc).
- Serverul nu estimează `pasi_total`: îl pune producătorul, doar când lucrarea își știe totalul.
- `capabilitati`: `pasi-lucru`.

Exemplu, un `lucreaza` cu pași (corpul unui `POST /api/asistent/fir`):

```json
{"cine": "asistent", "tip": "lucreaza", "text": "Caut pe eMAG", "raspuns_la": "m_ab12cd34ef56",
 "pasi": [{"unealta": "lucru", "eticheta": "Caut pe eMAG"}, {"unealta": "lucru", "eticheta": "Compar prețurile"}],
 "pasi_total": 5}
```

Rollback: `git revert`; rândurile scrise rămân cu câmpurile în plus, ignorate.

## v1.18 (2026-12-06, scoatere): cardul înghețat al browserului a plecat

Cardul înghețat din v1.12 (cheia `browser` a mesajului) era moștenire a chatului vechi. Torqa nu o mai citește: linia de lucru a lui Torq arată pașii, browserul viu și Take over (decizia Knowledge
`references/decizii/2026-12-05-chat-unic-browser-comun.md`). Serverul scria totuși câte un JPEG pe tură și putea lăsa în chat rândul gol „My browser, as I left it.”.

Ce nu mai face:
- **`POST /fir/<id>/stare`** cu `gata|eroare` doar schimbă starea: nu mai copiază `cadru.jpg` ca atașament `a_<12 hex>.jpg`, nu mai pune `browser` pe ultimul mesaj al lui Torq și nu mai adaugă
  mesajul `info` „My browser, as I left it.”. Dispar `asistent._ataseaza_cadru_inghetat`, `calculator.cadru_inghetat`, `calculator.TEXT_CARD_INGHETAT` și `calculator.URMA_FIR`.
- **Cheia `browser` nu mai iese** în `GET /api/asistent`, `fir/noi` și fluxul SSE, nici pe rândurile vechi care o au pe disc; `eveniment` (predarea) rămâne.

Ce rămâne neschimbat: `cadru.jpg` și `browser.json` (le scrie proxy-ul) se citesc în continuare, pentru `GET /api/asistent/calculator` (câmpul `browser` al acelui răspuns, alt câmp decât cel al mesajului) și
`GET …/calculator/cadru`, adică pentru browserul viu din Torqa. Pleacă și `preluat_la`, pe care îl citea doar cardul: preluarea nu-l mai scrie (rândurile vechi îl păstrează, nu iese în `GET`).

**Compatibilitate.** Scoatere de câmp, dar fără cititor: Torqa nu citea `browser` pe mesaj. Un Torqa vechi care l-ar fi citit arată rândul „My browser, as I left it.” doar pe mesajele deja scrise (nu mai apar altele).
Capabilitățile nu se schimbă. Fără schemă, fără migrare: rândurile vechi își păstrează `browser` pe disc (inofensiv, nu se mai servește), iar atașamentele `a_<id>.jpg` rămân și se servesc.

**Rollback.** `git revert` al commitului v1.18; nimic de refăcut pe date.

## v1.19 (2026-12-06, aditiv): audio și video în fir

Ion a cerut să primească de la Torq fișiere audio și video în chat, cu player, nu doar descărcare (mesajul din fir m_191d52; proba: un TTS wav de 27 s la 24 kHz are 1,3 MB).

- **`POST /api/asistent/atasamente`** primește și wav, mp3, ogg, m4a, mp4 și webm, tot după octeți (`_tip_media`): `RIFF….WAVE` → `audio/wav`; antetul ID3v2 (versiunea 2-4) sau un cadru
  MPEG Layer III valid → `audio/mpeg`; `OggS` → `audio/ogg`; antet EBML cu DocType `webm` → `video/webm`; cutia `ftyp` cu marca `M4A `/`M4B ` → `audio/mp4`, cu o marcă MP4 de pe listă
  (`isom`, `iso2`-`iso6`, `mp41`, `mp42`, `avc1`, `dash`, `M4V `, `MSNV`, `mmp4`) → `video/mp4` (sau `audio/mp4` când numele spune `.m4a`). Nu trec: QuickTime (`qt  `), Matroska, HEIF/AVIF,
  AAC brut (ADTS), FLAC, AVI, MPEG Layer I/II, BOM-ul UTF-16 LE (ar arăta ca un cadru Layer I) și un text care începe cu „ID3 ”. Limitele rămân: 10 MB, 20 pe oră, 4 pe mesaj.
- **`TIPURI_DECLARATE`** primește numele uzuale: `audio/wav`, `audio/x-wav`, `audio/wave`, `audio/vnd.wave`, `audio/mpeg`, `audio/mp3`, `audio/ogg`, `application/ogg`, `audio/mp4`,
  `audio/x-m4a`, `audio/m4a`, `video/mp4`, `video/webm`, `audio/webm`.
- **`GET …/atasamente/<id>`** le servește `inline`, cu tipul din octeți și Range (playerul sare în fișier); `?descarca=1` rămâne `attachment`. `fisiere` pe mesaj le poartă ca pe celelalte.
- **`CSP_TORQA`** (`blueprints/torqa_web.py`) primește `media-src 'self' blob:`: playerul redă octeții citiți cu sesiunea dintr-un object URL, iar `default-src 'self'` nu acoperă `blob:`.
  Proba: pe build-ul Torqa în harness, fără directivă Chromium refuză sursa (`MEDIA_ERR_SRC_NOT_SUPPORTED`, cod 4, „Loading media from 'blob:…' violates…”), cu ea wav-ul și mp4-ul de 27 s
  își încarcă durata. Meta-ul CSP din `src/index.html` (torqa-sp) a primit aceeași directivă: el e singurul care contează în aplicația Android.

Cine le trimite: unealta `ataseaza` a conducătorului (Knowledge, `tools/asistent/conducator_mcp.py`, `TIPURI_ATASAT`). Cine le arată: Torqa, cu `<audio>` / `<video>` deasupra cardului fișierului
(`pif-asistent-media-player.component.ts`). Compozitorul din Torqa nu le oferă lui Ion: v1.19 e pentru fișierele lui Torq.

**Compatibilitate.** Aditiv, fără capabilitate nouă: clientul alege playerul după `tip`; un Torqa vechi le arată ca fișier generic (cardul descarcă), iar un server vechi răspunde 415 la urcare.
Fără schemă, fără migrare.

**Rollback.** `git revert` al commitului v1.19; atașamentele audio/video deja urcate rămân pe disc, dar nu se mai găsesc (extensia lor iese din `EXTENSII_ATASAMENT`), deci mesajele le pierd din `fisiere`.

## v1.26 (2026-12-13, aditiv): ruta notificării e locul mesajului

Până acum orice push purta `deschide: /system?tab=asistent&msg=<id>`: aplicația deschidea pagina Torq, care o muta apoi în locul
mesajului. Ediția de știri (`loc: activitate`) ajungea astfel în System, nu în News (Ion, 2026-12-13). Acum `deschide` e hotărât de
`asistent_loc.ruta`, după `loc` și `ref`:

| mesajul | `deschide` |
|---|---|
| rezultatul unui șablon de știri (`ref.tip: stiri`, în afara chatului) | `/news` pentru `stirile-zilei`, altfel `/news?t=<șablon>` |
| `loc: sistem`, `activitate` | `/system?msg=<id>` (System, la rândul mesajului) |
| `loc: lucru` | `/torq/work` |
| restul (`chat`, `idei`, `stiri`, fără `loc`) | `/torq?msg=<id>` |

`idei` rămâne pe pagina Torq, care sare la Work › Suggestions: ancora `#suggestions` nu încape într-o rută de push (aplicația
refuză `#`). Orice versiune a aplicației deschide aceste rute; exemplul din § Push FCM arată forma veche.

## v1.27 (2026-12-13, aditiv): propunerile regândite (`dovada`, `maine`, `vazut`)

Ion: „trebuie gândite mai bine și propunerile, cum vin și cum sunt meditate”; a ales pe card „Da, ambele părți”. Analiza și regulile sunt în
Knowledge, `references/decizii/2026-12-13-propunerile-lui-torq.md`. Serverul primește trei lucruri, toate pe cardurile brieful-ui (v1.10):

- `propunere.dovada` (opțional): `{sursa: 1–20, text: 1–160}`, de la ce a pornit Torq („Inbox”, „14 fire închise, cel mai vechi din 9 noiembrie”).
  Câmp necunoscut sau gol: 400 cu calea. Se stochează și se servește mereu cheia (`null` când lipsește, și la cardurile de dinainte).
- `POST /api/asistent/fir/<id>/carduri/<card_id>` primește și `raspuns: maine`: se pune pe card ca „da” și „nu” (deci e același pe toate
  dispozitivele), iar mesajul lui Ion din coadă poartă `card.raspuns: maine` și textul „Mâine: <descrierea>”. Conducătorul repune propunerea
  în așteptare pentru brieful zilei următoare, fără tură de model. `motiv` rămâne doar la `nu`. Același răspuns a doua oară: 200; altul: 409.
- `POST /api/asistent/fir/<id>/carduri/<card_id>/vazut` (sesiune sau orice Bearer; corpul nu contează): pune pe card `vazut`, momentul în care
  Torqa a avut propunerea pe ecran. Prima cerere câștigă; nu intră niciun mesaj în fir și nu pleacă push. 404 fără mesaj sau card, 409 pe un
  card fără propunere. Răspuns `{id, card, vazut}`. Cardul din vedere poartă mereu `vazut` (`null` până atunci). Asistentul îl citește din
  `GET /api/asistent`: cele 48 de ore până la „ignorată” curg de la `vazut`, nu de la trimiterea brieful-ui.

`capabilitati` primește `propuneri`: asistentul trimite `dovada` și ține evidența „văzut” doar spre un server care o are, iar Torqa trimite
`maine` și `vazut` la fel. Fără schemă și fără migrare. Un Torqa vechi ignoră cheile noi și ține „Tomorrow” pe dispozitiv, ca până acum.

Teste: `CarduriV110` (`test_dovada_*`, `test_maine_*`, `test_vazut_*`).

## v1.28 (2026-12-16, aditiv): mesajul corectat îl înlocuiește pe cel vechi

Ion a aprobat mișcarea lui Torq (Knowledge, `references/decizii/2026-12-16-torq-miscare.md`, decizia 4): Edit aduce cuvintele unui mesaj
trimis înapoi în câmp, iar la retrimitere mesajul vechi și răspunsul lui ies din fir. Ion, 2026-12-16: serverul le marchează, ca să nu
reapară pe alt dispozitiv sau după o reinstalare.

- `POST /api/asistent/fir` al lui Ion primește `inlocuieste`: id-ul unui mesaj al lui Ion (`m_…`). În aceeași scriere cu mesajul nou,
  mesajul vechi și mesajele asistentului cu `raspuns_la` = el primesc `inlocuit_de` = id-ul nou. Rândurile rămân în fir: conducătorul și
  urmele le văd, Torqa nu le mai arată. 400 la un id greșit, 404 fără mesaj, 409 pe un mesaj care nu e al lui Ion sau e deja înlocuit.
- Fiecare mesaj din vedere poartă `inlocuit_de` (`null` la cele neînlocuite). Rândurile marcate primesc `rev` nou, deci delta le aduce.

`capabilitati` primește `inlocuire`: Torqa trimite `inlocuieste` doar spre un server care o are. Fără schemă și fără migrare.

Teste: `InlocuireV128`.

## Ce nu intră

- Web push în browser (desktop): nu; pagina se reîmprospătează la deschidere și la 60 s cât e vizibilă. (Web push-ul vechi, cu `pywebpush`,
  a plecat odată cu interfața veche: eticheta `inainte-de-retragere`, `blueprints/push.py`. Din el nu s-a refolosit cod: era VAPID/aes128gcm,
  cu abonamente de browser; FCM HTTP v1 e alt protocol.)
- Telegram rămâne rezerva asistentului când `push.trimise == 0`.

## Rollback

Fără schemă și fără migrare: se scoate blueprint-ul din `app.py` (sau `git revert`) și se poate șterge `uploads/asistent/`. Torqa fără rutele
astea arată pagina System fără hub; asistentul cade pe Telegram.
