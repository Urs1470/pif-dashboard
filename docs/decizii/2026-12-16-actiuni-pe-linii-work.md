# 2026-12-16 — Retry, Tomorrow, Cancel și Follow up pe rândurile din Work

Ce se schimbă pentru Ion: pe rândurile „Stopped” și „Queued” din Work, și pe un rezultat „Ready for review”, butoanele au unde să trimită. Aditiv, `/api/asistent` v1.30: Torqa
vechi ignoră rutele noi. Specificația a scris-o agentul Work (`abateri-work.md`, „Faza 4”); alegerile de mai jos le-am făcut după deciziile existente, fără întrebări.

## Ce există și de ce nu s-a putut refolosi ruta de Stop pentru „Cancel”

- Un lucru intră în coadă prin `coada.py add` (Torq sau „Give to Claude”); taskul e un `global_task` al listei `sistem`, cu starea în titlu („Claude eșuat [ionpc]: …”). Starea o mută doar
  `coada.py` (`reia`, `anuleaza`, `continua`, `opreste`), pe laptop. pif-dashboard nu are logica asta și nu o copiază: ar fi două implementări ale titlului-stare.
- `POST /fir/<replyTo>/oprire` (`blueprints/asistent.py`, `post_oprire`) pune `oprire_ceruta` doar pe un mesaj al lui Ion `nou` sau `preluat`; un mesaj trimis în coadă e `gata` (`atentie.py`
  `stare_mesaj(…, 'gata', task_id=…)`), deci ruta dă 409, iar când merge doar pune un semn pe care îl citește tura conducătorului (`GET …/oprire`), nu taskul din coadă. **Nu anulează un lucru neînceput.**
  Pentru un lucru care rulează, oprirea o face `coada.py opreste` (decizia Knowledge `2026-12-05-coada-incheiere-oprire-torq.md`), nu ruta asta.
- Drumul existent al lui Ion spre mașină e coada de acțiuni: serverul o scrie (`POST /actiune`), asistentul o ia (`GET /actiuni`), o aplică și o confirmă (`/consumat`). „Give to Claude” pe
  `claude:<task>` e deja `coada.py reia`, iar „Tomorrow” pe un rezultat al cozii e deja `amana`. Rândurile din Work reutilizează exact asta.

## Contractul v1.30

1. `POST /api/asistent/fir/<id>/lucrare`, corp `{actiune: "reincearca"|"maine"|"anuleaza", zile?: 1-31}` (`zile` doar la `maine`, implicit 1). Sesiune sau orice Bearer valid, tokenul de dispozitiv inclus.
   `<id>` = linia din fir (rândul „Stopped” `c:<id>` sau „Queued” `w:<id>`): mesaj al asistentului, tip `lucreaza` sau `info`, cu `task_id`.
   - Efect: un rând în coada de acțiuni pe itemul `claude:<task_id>`: `reincearca` → actiunea `claude` (`coada.py reia`: același task, aceeași mașină, încercările la zero), `maine` → `amana` cu `zile`
     (memento „Revin” peste `zile` zile: la termen rezultatul revine în Needs you), `anuleaza` → `anuleaza` (`coada.py anuleaza`, doar un lucru neînceput; doar pe `lucreaza`).
   - 201 `{uid, item_id, actiune}`. Aceeași acțiune (și aceleași `zile`) pe același task cât încă așteaptă: 200 `{uid, item_id, actiune, deja: true}`, același `uid`, fără rând nou. Altă acțiune în
     așteptare pe task: 409. După `consumat`, o acțiune nouă se acceptă.
   - 400 corp greșit (câmp necunoscut, acțiune necunoscută, `zile` în afara 1–31 sau la altă acțiune); 401 fără token; 404 id invalid sau necunoscut; 409 mesajul nu e al asistentului, nu e `lucreaza`/`info`,
     n-are `task_id`, sau `anuleaza` pe `info`.
   - Răspunsul nu schimbă linia în „scheduled”: serverul n-are cum (starea o scrie `coada.py` în mesajul de stare, când asistentul aplică acțiunea).
2. `POST /api/asistent/fir/<id>/urmarire`, corp `{text?: 1-2000}` (lipsă sau `{}` = textul standard „Continuă de aici: ce urmează la lucrarea asta?”). `<id>` = mesajul asistentului (rezultatul din „Ready for review”).
   Scrie un mesaj al lui Ion cu `raspuns_la = <id>`, `stare: nou`, pe care îl preia conducătorul ca pe orice mesaj; intră în cele 30 pe oră (429). 201 `{id}`. Cât mesajul de urmărire e `nou` sau `preluat`, a doua cerere
   dă 200 `{id, deja: true}` fără mesaj nou; după ce s-a terminat, o cerere nouă face alt mesaj. Marcajul stă pe mesajul-țintă (`urmarire`, nu apare în vedere). 404 id invalid sau necunoscut, 409 mesajul e al lui Ion,
   400 text greșit, 401 fără token.
3. `capabilitati`: `actiuni-linie`.

## Alegeri

- **Follow up = mesaj de continuare, nu acțiune de registru.** Un rezultat n-are item de acțiune, iar „Open in chat” rămâne pentru discuție liberă. Mesajul în numele lui Ion cu `raspuns_la` e drumul pe care
  conducătorul îl cunoaște deja („Continuă”, răspunsurile la carduri, rezumatul unui articol cerut de server). Fără câmpul `alegere`: conducătorul îl tratează ca răspuns la o întrebare și ar ignora textul.
- **Tomorrow = `amana`, nu „reprogramează rularea”.** Așa se comportă deja „Tomorrow” pe un rezultat al cozii; o reprogramare a rulării (`Nu înainte de`) există doar la `coada.py add --scadenta`. Dacă Ion o vrea, e o
  schimbare în coada din Knowledge.
- **Serverul nu atinge coada.** Pune intenția; o aplică `coada.py` pe laptop. Nu s-a copiat logica titlului-stare.

## Ce mai trebuie în Knowledge (nefăcut aici)

- `tools/asistent/atentie.py`, `_aplica_actiune`: acțiunea `anuleaza` pe `claude:<tid>` → `coada.py anuleaza <tid>` (azi `ACT_BACKEND` n-o cunoaște: rândul se consumă `fail`, „acțiune necunoscută”, deci Cancel nu face nimic
  până atunci). `reincearca` și `maine` nu cer nimic: sunt `claude` și `amana` pe un item `claude:<tid>`.
