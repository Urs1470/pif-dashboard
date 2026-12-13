# Locul unui mesaj din firul asistentului (contractul `/api/asistent` v1.14, decizia 2026-11-22-asistent-in-torqa.md, sectiunea v1.14).
# Torq are UN singur fir si un singur context; `loc` spune doar UNDE se arata un mesaj in Torqa: `chat` in chat, `lucru` in tabul Work,
# `activitate` in System > Activity (fara insemn), `sistem` in System > Needs you, `idei` in tabul Ideas, `stiri` (v1.23) nicaieri in chat: cererea
# de rezumat a unui articol din News si raspunsul lui Torq. Il hotaraste serverul, la fiecare scriere, cand corpul nu are `loc` explicit (mesajele
# asistentului si ale masinilor); mesajul lui Ion e mereu `chat`, in afara de cererea de rezumat, pe care ruta ei o scrie explicit cu `stiri`.
# Un raspuns mosteneste locul parintelui cand acela nu e `chat` (regula 4), deci raspunsul la o cerere `stiri` ramane `stiri`.
#
# Modulul nu importa nimic din proiect: il folosesc magazia firului (`asistent_fir.Tranzactie.adauga`, pentru fiecare mesaj nou) si migrarea
# v49 -> v50 din `database.py` (`completeaza`, pentru randurile deja scrise), deci regulile sunt scrise o singura data.

import json
import logging
import re
import time

logger = logging.getLogger('pif_dashboard')

LOCURI = ('chat', 'lucru', 'activitate', 'sistem', 'idei', 'stiri')   # `stiri` (v1.23): cererile de rezumat ale articolelor din News si raspunsurile lor, in afara chatului
PLAFON_CHAT = 500
PLAFON_ALTELE = 300
PLAFOANE = {loc: (PLAFON_CHAT if loc == 'chat' else PLAFON_ALTELE) for loc in LOCURI}   # cate mesaje tine firul pe fiecare loc

TIPURI_DE_LUCRU = ('lucreaza', 'asteapta')           # liniile de progres ale unei lucrari


def clasifica(r, loc_mesaj, primul_cu_task):
    """Locul mesajului `r` (dict), dupa regulile din contract, in aceasta ordine:
      1. `cine == 'ion'` -> chat;  2. `tip == 'brief'` -> chat;  3. `tip == 'alerta'` -> sistem;
      4. `raspuns_la` arata un mesaj existent P: cand P e in chat, `lucreaza`/`asteapta` si `info` cu `task_id` -> lucru, restul -> chat;
         cand P nu e in chat, mesajul ia locul lui P;
      5. fara `raspuns_la` utilizabil, dar cu `task_id`: lucrarea e „ceruta” daca cel mai vechi mesaj cu acelasi `task_id` (sau mesajul
         la care el raspunde) e in chat. Ceruta: `rezultat` -> chat, restul -> lucru. Neceruta (sau fara mesaj mai vechi): `rezultat` ->
         activitate, restul -> lucru;
      6. `rezultat` -> activitate;  7. `lucreaza`/`asteapta` -> lucru;  8. `info` -> activitate;  9. orice altceva -> chat.
    `loc_mesaj(id)` intoarce locul unui mesaj DEJA in fir (sau None); `primul_cu_task(task_id)` intoarce `(loc, raspuns_la)` al celui mai vechi
    mesaj anterior cu acel `task_id` (sau None). Cele doua ocolesc baza, ca aceeasi functie sa serveasca si scrierea, si completarea."""
    cine, tip = r.get('cine'), r.get('tip')
    if cine == 'ion' or tip == 'brief':
        return 'chat'
    if tip == 'alerta':
        return 'sistem'
    task_id = r.get('task_id') if isinstance(r.get('task_id'), str) and r.get('task_id') else None
    parinte = r.get('raspuns_la')
    loc_parinte = loc_mesaj(parinte) if isinstance(parinte, str) and parinte else None
    if loc_parinte in LOCURI:
        if loc_parinte != 'chat':
            return loc_parinte
        if tip in TIPURI_DE_LUCRU or (tip == 'info' and task_id):
            return 'lucru'
        return 'chat'
    if task_id:
        prim = primul_cu_task(task_id)
        ceruta = False
        if prim is not None:
            loc_prim, raspunde_la = prim
            ceruta = loc_prim == 'chat' or (isinstance(raspunde_la, str) and loc_mesaj(raspunde_la) == 'chat')
        if tip == 'rezultat':
            return 'chat' if ceruta else 'activitate'
        return 'lucru'
    if tip == 'rezultat':
        return 'activitate'
    if tip in TIPURI_DE_LUCRU:
        return 'lucru'
    if tip == 'info':
        return 'activitate'
    return 'chat'


# --------------------------------------------------------------------------- ruta notificarii (v1.26)

SABLON_STIRI_SISTEM = 'stirile-zilei'               # editia zilei din News (`blueprints/stiri.py`)
_ID_IN_RUTA = re.compile(r'^[A-Za-z0-9_-]{1,80}$')  # ce poate sta intr-o ruta fara codare (aplicatia refuza o ruta cu alte caractere)


def ruta(r):
    """Ruta din Torqa pe care o deschide atingerea notificarii mesajului `r` (campul `deschide` al push-ului; Ion, 2026-12-13: fara ocolul prin
    pagina Torq, care muta apoi aplicatia in locul mesajului). Dupa `loc`, cu aceleasi destinatii ca `torqMessageRoute` din Torqa:
      rezultatul unui sablon de stiri (`ref.tip: stiri`, in afara chatului) -> `/news` (editia zilei) sau `/news?t=<sablon>`;
      `sistem`, `activitate` -> `/system?msg=<id>` (System, la randul mesajului);  `lucru` -> `/torq/work`;
      restul (`chat`; `idei`, a carui ancora `#suggestions` nu incape intr-o ruta de push; `stiri`; fara `loc`) -> `/torq?msg=<id>`: pagina Torq
      aduce mesajul pe ecran sau, pentru unul din afara chatului, deschide locul lui."""
    id_ = r['id']
    loc = r.get('loc')
    ref = r.get('ref') if isinstance(r.get('ref'), dict) else None
    if (loc not in (None, 'chat') and r.get('cine') == 'asistent' and r.get('tip') == 'rezultat' and ref is not None
            and ref.get('tip') == 'stiri' and isinstance(ref.get('id'), str) and _ID_IN_RUTA.match(ref['id'])):
        return '/news' if ref['id'] == SABLON_STIRI_SISTEM else '/news?t=%s' % ref['id']
    if loc in ('sistem', 'activitate'):
        return '/system?msg=%s' % id_
    if loc == 'lucru':
        return '/torq/work'
    return '/torq?msg=%s' % id_


# --------------------------------------------------------------------------- cautari in baza (pentru o scriere noua)

def loc_in_baza(conn):
    """`loc_mesaj` peste tabela: locul din coloana, sau None cand mesajul nu e in fir (sau n-are inca loc)."""
    def cauta(id_):
        rand = conn.execute('SELECT loc FROM asistent_fir WHERE id = ?', (id_,)).fetchone()
        return rand[0] if rand else None
    return cauta


def primul_task_in_baza(conn):
    """`primul_cu_task` peste tabela: cel mai vechi mesaj cu `task_id`-ul dat (documentul nu are coloana pentru el, deci `json_extract`)."""
    def cauta(task_id):
        rand = conn.execute("SELECT loc, json_extract(rand, '$.raspuns_la') FROM asistent_fir "
                            "WHERE json_extract(rand, '$.task_id') = ? ORDER BY pos LIMIT 1", (task_id,)).fetchone()
        return (rand[0], rand[1]) if rand else None
    return cauta


def clasifica_in_baza(conn, r):
    """Locul unui mesaj nou, citind firul de pe conexiunea tranzactiei de scriere (mesajul nu e inca in tabela)."""
    return clasifica(r, loc_in_baza(conn), primul_task_in_baza(conn))


# --------------------------------------------------------------------------- randurile de dinaintea v50

def completeaza(conn, acum_ms=None):
    """Pune `loc` (coloana si documentul) pe fiecare rand care nu-l are, in ordinea firului, cu aceleasi reguli ca la o scriere. Idempotent:
    un rand care are deja `loc` ramane cum e (dar intra in contextul celor de dupa el), iar fara randuri de completat nu face nimic. Randurile
    schimbate primesc `rev` nou, in ordinea firului, peste cel mai mare existent: un client care citeste doar ce s-a schimbat (`?dupa=`) vede
    campul nou pe mesajele vechi. Un document care are deja `loc` doar isi pune coloana; unul ilizibil primeste coloana `chat` si nu se atinge. Tranzactia o inchide apelantul
    (`commit`); aici se deschide doar daca nu e una deschisa, cu blocarea de scriere (doi workeri care pornesc deodata: o face unul).
    Intoarce {loc: cate} pentru randurile completate acum."""
    if conn.execute('SELECT 1 FROM asistent_fir WHERE loc IS NULL LIMIT 1').fetchone() is None:
        return {}
    if not conn.in_transaction:
        conn.execute('BEGIN IMMEDIATE')
    randuri = conn.execute('SELECT pos, id, loc, rand FROM asistent_fir ORDER BY pos').fetchall()
    if not any(r[2] is None for r in randuri):                  # alt worker a completat intre timp
        return {}
    loc_dupa_id, primul_task = {}, {}
    rev = max(acum_ms if acum_ms is not None else int(time.time() * 1000), conn.execute('SELECT COALESCE(MAX(rev), 0) FROM asistent_fir').fetchone()[0])
    numarate, schimbari = {}, []
    for pos, id_, loc, document in randuri:
        try:
            r = json.loads(document)
            if not isinstance(r, dict):
                r = None
        except (ValueError, RecursionError):
            r = None
        if loc is None:
            if r is None:
                logger.warning('Asistent: randul %s are documentul ilizibil; primeste loc=chat doar in coloana', id_)
                loc = 'chat'
                schimbari.append((loc, None, pos))
            elif r.get('loc') in LOCURI:                       # documentul are deja `loc` (coloana a ramas goala): coloana il ia, documentul nu se atinge
                loc = r['loc']
                schimbari.append((loc, None, pos))
            else:
                loc = clasifica(r, loc_dupa_id.get, lambda t: primul_task.get(t))
                r['loc'] = loc
                rev += 1
                schimbari.append((loc, (json.dumps(r, ensure_ascii=False), rev), pos))
            numarate[loc] = numarate.get(loc, 0) + 1
        loc_dupa_id[id_] = loc
        if r is not None and isinstance(r.get('task_id'), str) and r.get('task_id') and r['task_id'] not in primul_task:
            primul_task[r['task_id']] = (loc, r.get('raspuns_la'))
    for loc, nou, pos in schimbari:
        if nou is None:
            conn.execute('UPDATE asistent_fir SET loc = ? WHERE pos = ?', (loc, pos))
        else:
            conn.execute('UPDATE asistent_fir SET loc = ?, rand = ?, rev = ? WHERE pos = ?', (loc, nou[0], nou[1], pos))
    logger.info('Asistent: loc pus pe %d randuri din fir: %s', len(schimbari), numarate)
    return numarate
