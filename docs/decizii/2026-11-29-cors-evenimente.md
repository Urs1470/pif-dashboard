# 2026-11-29 CORS ingust pentru fluxul de evenimente al asistentului

Aplicatia Android Torqa (Capacitor) ruleaza in WebView pe originea `https://localhost`. Fluxul `GET /api/asistent/evenimente`
(v1.9, `2026-11-22-asistent-in-torqa.md`) il citeste cu `fetch`-ul original al WebView-ului, fiindca CapacitorHttp asteapta
tot corpul si un flux n-ar ajunge niciodata. Cererea e cross-origin, iar serverul nu trimitea niciun antet CORS: browserul o
refuza inainte sa citeasca ceva (clientul o vedea ca eroare de retea si, dupa doua incercari, punea fluxul deoparte).

- **Ce face.** `cors.py` (`init_cors`, inregistrat in `app.py` langa `init_csrf`): pe `GET /api/asistent/evenimente` si
  numai pe ea, daca `Origin` e exact `https://localhost` sau `capacitor://localhost`, raspunsul poarta
  `Access-Control-Allow-Origin: <originea>` si `Access-Control-Expose-Headers: ETag`. Preflight-ul (`OPTIONS` cu originea
  permisa si `Access-Control-Request-Method: GET`) primeste 204 cu `Allow-Methods: GET`, `Allow-Headers: Authorization,
  X-Torqa, Last-Event-ID, If-None-Match` si `Max-Age: 600`.
- **Ce nu face.** Niciun `Access-Control-Allow-Credentials` (aplicatia trimite Bearer, nu cookie: `credentials: 'omit'`).
  Nicio alta cale, origine sau metoda nu se schimba: o origine straina (alt port, alta schema, subdomeniu, `null`) nu primeste
  niciun antet CORS, un preflight pentru `POST` nu primeste nimic, `OPTIONS` pe alte cai ramane raspunsul Flask (200 cu `Allow`).
  Pe calea CORS orice raspuns primeste `Vary: Origin`, si cel pentru origini straine, ca un cache sa nu dea raspunsul unei
  origini alteia.
- **Preflight fara autentificare si fara limita de cereri.** Browserul nu pune `Authorization` pe preflight, iar `before_request`
  al CORS merge inaintea limitei de cereri din `before_request_func`: un preflight n-are cum primi 429 (un 429 fara antete CORS
  ar fi aratat aplicatiei o eroare de retea, nu un status). Raspunsul nu poarta nicio informatie.
- **Si erorile poarta antetele** (401, 429, 400 de la `?dupa=`): fara ele `fetch` se respinge fara status, iar clientul nu poate
  deosebi un 401 (nu mai reincerca) de o cadere de retea.
- **De ce numai fluxul.** `GET /api/asistent` (citirea ieftina cu `?dupa=` si `If-None-Match`) trece prin `HttpClient`, nu prin
  `fetch`: pe Android, cu `CapacitorHttp.enabled` (`capacitor.config.ts`), e nativ si nu are CORS; pe web e acelasi origin.
  Daca vreodata trece prin `fetch`, se adauga calea in `cors.CAI` (antetul `If-None-Match` e deja in lista, `ETag` expus).
- **De ce nu `*`.** Serverul e public si are cookie de sesiune pentru Torqa web; originile se listeaza exact.

Codul: `cors.py`, `app.py` (`init_cors`). Probe: `teste/test_cors.py` (14), `teste/test_asistent.py`
`EvenimenteV19.test_fluxul_curge_la_fel_cu_antetele_cors_ale_aplicatiei`.

Rollback: `git revert`. Fara schema, fara migrare; aplicatia revine la starea de dinainte (fluxul refuzat, citire prin timer).

## De verificat dupa deploy (nerulat: nu s-a apelat serverul de productie)

Prin tunel (`cloudflared` -> gunicorn), nu pe loopback:

1. Preflight: `curl -si -X OPTIONS -H 'Origin: https://localhost' -H 'Access-Control-Request-Method: GET' -H
   'Access-Control-Request-Headers: authorization,x-torqa,last-event-id' https://pif.iupif.org/api/asistent/evenimente`:
   asteptat 204 cu cele trei antete `Access-Control-*`. Daca primeste 403 sau o pagina de provocare, o regula Cloudflare
   (WAF, Bot Fight Mode) taie `OPTIONS` sau cererile fara user-agent de browser.
2. Fluxul: `curl -sN -H 'Origin: https://localhost' -H 'Authorization: Bearer <token>' .../api/asistent/evenimente`: `retry: 2000`
   si `event: conectat` trebuie sa apara imediat, apoi `: ping` la 15 s, nu toate odata dupa 5 minute (ar fi buffer undeva).
   `Content-Encoding` trebuie sa lipseasca (comprimarea poate tine octetii pana umple un bloc) si `cf-cache-status` sa nu fie `HIT`.
3. Inchiderea: serverul inchide fluxul dupa 5 minute (`FLUX_EV_TOTAL_S`); tunelul n-ar trebui sa-l taie mai devreme.
   Cloudflare inchide o conexiune fara niciun octet circa 100 s; pingul de 15 s e sub prag.
4. Gunicorn: fluxurile multiple merg doar sub `--worker-class gthread`; sub un worker sync raspunsul e `event: ocupat` (cu antetele CORS).
