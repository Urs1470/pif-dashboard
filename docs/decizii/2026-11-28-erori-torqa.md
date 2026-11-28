# 2026-11-28 Erorile Torqa ajung pe server: `/api/torqa/erori` v1

Ion, 2026-11-28 (studiul loopurilor, punctele 10 si 13): erorile necapturate din Torqa (web si Android) ramaneau intr-un jurnal local;
acum se trimit aici, deduplicate, iar o eroare NOUA devine o lucrare in coada lui Claude, care scrie intai un test care pica si apoi o repara.
Aici e partea de server. Clientul e in torqa-sp (`global-error-handler.class.ts`), jobul si linia din brief in Knowledge
(`tools/erori_torqa.py`, `tools/asistent/atentie.py`).

- **Fisier, nu tabela.** `uploads/torqa-erori/erori.json` (`{amprenta: intrare}`, scris atomic, sub blocare, cel mult 500 de intrari)
  in loc de o tabela si o migrare v49: tiparul `sistem.py` / `materiale.py`; telemetria se reface singura (o eroare care mai apare isi face
  intrarea la loc), deci nu cere schema si nici backup. Daca Ion vrea tabela, se schimba doar `_citeste` / `_scrie`.
- **Amprenta o calculeaza clientul** (16 caractere hex din mesajul normalizat + primul cadru din stiva), ca sa deduplice si local. Serverul
  tine prima aparitie (`mesaj`, `frame`, `ruta`), `nr`, `prima`/`ultima`, ultimele 10 `versiuni`, `platforme`.
- **Date personale: niciuna.** Corpul are doar `v, fp, mesaj, frame?, versiune, ruta, platforma`; mesajul cel mult 300 de caractere, fara
  caractere de control, corpul cel mult 4096 de octeti (413). Orice alt camp da 400 cu calea lui. Clientul scoate din mesaj ce seamana a
  continut al lui Ion; serverul nu poate recunoaste continut, deci n-are o a doua plasa.
- **Rute:** `POST /api/torqa/erori` (sesiune cu CSRF, tokenul de dispozitiv sau cel de masina) -> `{ok, nou, nr, redeschisa}`; `GET /api/torqa/erori[?stare=]`
  -> `{v, generat, total, numarate, erori[]}`; `POST /api/torqa/erori/<fp>/stare` `{stare, job?}` (`nou` -> `in_reparat` cere `job` si pune
  `job_la` -> `inchis` pune `inchis_la`; aceeasi stare = `schimbat: false`). Ultimele doua doar cu tokenul de masina: `utils.DEVICE_TOKEN_WRITE_ONLY`
  (dispozitivul doar scrie la `/api/torqa/erori`) si prefixul `/api/torqa/erori/` in `DEVICE_TOKEN_DENIED`. Un token furat nu poate citi lista si nu poate
  schimba starea, dar poate raporta: de aceea raportarile au limite pe token (sesiune, masina, dispozitiv), cu `ratelimit.LimitaIncercari`
  (SQLite, comuna workerilor, un fisier pentru fiecare fereastra): cel mult 30 de raportari pe ora si 10 amprente NOI pe zi, peste = 429 fara scriere.
  Amprentele false de pana la 10 pe zi tot pot ajunge in coada; de asta jobul din Knowledge prefera amprentele repetate (cel putin 3 aparitii sau doua zile).
- **Redeschidere.** O amprenta `inchis` care reapare intr-o versiune de aplicatie nevazuta pana atunci pentru ea revine `nou`: reparatia n-a tinut.
  Istoricul ramane (`inchideri`, `redeschideri`, `redeschisa_la`, iar `job`, `job_la` si `inchis_la` nu se sterg, deci plafonul pe zi o numara in continuare).
  Aceeasi versiune nu redeschide: un telefon care n-a primit reparatia nu e o regresie.
- **Plafon:** la 500 de amprente, una noua scoate cea mai veche `inchis`; fara `inchis`, 429. Plafonul de 2 lucrari pe zi si alegerea amprentelor
  sunt ale jobului din Knowledge (care citeste `job_la`), nu ale serverului.

Cod: `blueprints/torqa_erori.py`, `utils.py`. Teste: `teste/test_torqa_erori.py`.
