# Sabloanele de stiri (v51): pagina News din Torqa si cererile lui Torq catre ea.
# Decizia: docs/decizii/2026-12-10-sabloane-stiri.md. Tabela `sabloane_stiri` (numele `sabloane` e al sabloanelor de lucrare, v44).
#
# Rute (toate cu `login_required`; tokenul de dispozitiv al Torqa le poate folosi pe toate, in afara de `PUT .../rulare`):
#   GET    /api/stiri/sabloane                   lista, `sablon` inaintea lui `cerere`, apoi `ordine`, `creat`
#   POST   /api/stiri/sabloane                   creeaza (id dat de client; acelasi id a doua oara: 409, clientul trece pe PUT)
#   PUT    /api/stiri/sabloane/<id>              schimba nume, cerinta, surse, sectiuni, fereastra_ore, program, ordine, tip (merge partial)
#   DELETE /api/stiri/sabloane/<id>              204; sablonul sistem `stirile-zilei` nu se sterge (409); i se sterg si articolele (v52), in afara de cele salvate sau evidentiate
#   POST   /api/stiri/sabloane/<id>/ruleaza      „ruleaza acum”: cerut_la = acum, rulare = asteapta (409 daca lucreaza de sub 45 de minute)
#   PUT    /api/stiri/sabloane/<id>/rulare       DOAR masina/sesiune (dispozitivul: 403): starea rularii, scrisa de rulantul din Knowledge;
#                                                `surse` (2026-12-13): starea fiecarei surse la rularea asta, strânsă în `rulare.surse` (vezi `_stare_surse`)
#   POST   /api/stiri/surse/verifica             verificarea unei adrese inainte sa intre ca sursa (blueprints/stiri_surse.py)
#
# Sursele (2026-12-13, Torqa › News › Sources): fiecare sursa e {tip, valoare} plus, optional, `nume` (cum o arata Torqa), `grup` (Moldova,
# AI...: doar ordoneaza lista) si `oprita` (true: ramane in lista, dar rulantul n-o citeste). Cheile lipsa nu se scriu, deci o sursa veche
# ramane exact cum era. Sablonul sistem `stirile-zilei` isi primeste si el sursele prin PUT (cel mult SURSE_SISTEM_MAX); lista goala =
# rulantul citeste inca nota din vault (`Sistem_Stiri.md` § Surse). Sectiunile lui raman ale notei.
#   GET    /api/stiri/rezultate                  rezultatele din firul asistentului (tip `rezultat`, ref `stiri`, plus vechile „Știrile zilei, …”)
#   GET    /api/stiri/rezultate/<id>/citite      stirile citite dintr-un rezultat (v53): `{rezultat, citite: [cheie]}`; `<id>` = `id` din lista de rezultate
#   PUT    /api/stiri/rezultate/<id>/citite      `{cheie, citita?}` (PATCH la fel): pune sau scoate „citita” pe o stire; aceeasi valoare a doua oara nu schimba nimic
#   POST   /api/stiri/rezultate/<id>/citite/lot  `{chei: [cheie], citita?}`: la fel pe 1-100 de stiri deodata (butonul „marcheaza sectiunea citita”)
#
# Stirile citite sunt pe server ca telefonul si PC-ul sa arate aceeasi editie. `cheie` e opaca pentru server: o face Torqa (`<sectiune>/<12 hex din sha1
# al titlului>`), 1-80 de caractere din [a-z0-9/-]. Randurile unui rezultat pleaca odata cu mesajul lui din fir (trigger). Decizia: docs/decizii/2026-12-11-stiri-citite.md.
#
# Repetarea unei cereri (retea proasta): POST cu acelasi id da 409 cu id-ul in corp, fara nicio schimbare; PUT cu aceleasi valori nu schimba
# nimic (nici `modificat`); DELETE a doua oara da 404; `ruleaza` repetat cat sablonul asteapta doar muta `cerut_la`; PUT `rulare` repetat
# reface aceeasi stare (cu `la` nou); `citite` PUT/POST repetat nu schimba nimic (momentul citirii ramane cel dintai, `marcate: 0` la lot).
#
# Eroarea are forma `{'error': text}` ca in restul API-ului (409 la POST cu `id`); fiecare cerere esuata lasa un rand in log (ruta, status,
# motiv; niciodata corpul cererii).

import functools
import json
import logging
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from flask import Blueprint, jsonify, request

from blueprints import asistent, asistent_fir, asistent_loc
from database import SABLON_STIRI_SISTEM, get_db
from utils import generate_uuid, get_json_or_400, id_ocupat, login_required

logger = logging.getLogger('pif_dashboard')

stiri_bp = Blueprint('stiri', __name__)

RE_ID = re.compile(r'[a-z0-9_-]{1,40}')                 # ca la liste: id-ul il alege clientul
RE_SUBREDDIT = re.compile(r'[A-Za-z0-9_]{2,21}')
RE_ORA = re.compile(r'([01][0-9]|2[0-3]):[0-5][0-9]')
RE_MESAJ_ID = re.compile(r'm_[0-9a-f]{6,16}')           # id-ul unui mesaj din firul asistentului (raspunsul lui POST /api/asistent/fir)
RE_CONTROL = re.compile(r'[\x00-\x1f\x7f]')
RE_CHEIE_STIRE = re.compile(r'[a-z0-9/-]{1,80}')        # cheia unei stiri dintr-un rezultat; o face Torqa, serverul o tine opac

TIPURI = ('sablon', 'cerere')
TIPURI_SURSA = ('rss', 'reddit', 'site')
STARI_RULARE = ('asteapta', 'lucreaza', 'gata', 'esuat')
NUME_MAX, CERINTA_MAX = 80, 4000
SURSE_MAX, SURSA_URL_MAX = 40, 300
SURSE_SISTEM_MAX = 150                                  # editia zilei: 62 de feed-uri la mutarea din nota (2026-12-13)
SURSA_NUME_MAX, SURSA_GRUP_MAX = 80, 40
STARE_SURSA_EROARE_MAX = 200
SECTIUNI_MAX, SECTIUNE_TITLU_MAX, SECTIUNE_ITEMI_MAX = 12, 80, 20
FEREASTRA_MIN, FEREASTRA_MAX = 1, 720
ORDINE_MAX = 10 ** 6
CONTEXT_TEXT_MAX = 160
RULARE_VECHIME_MAX = timedelta(minutes=45)             # o rulare `lucreaza` mai veche de atat se considera abandonata
MASINA_MAX, EROARE_RULARE_MAX = 40, 1000
REZULTATE_ZILE_IMPLICIT, REZULTATE_ZILE_MAX, REZULTATE_MAX = 14, 60, 500
CITITE_LOT_MAX = 100                                    # chei pe un POST `.../citite/lot`
CAMPURI_CITITA = frozenset(('cheie', 'citita'))
CAMPURI_CITITE_LOT = frozenset(('chei', 'citita'))
PREFIX_ZILNIC = 'Știrile zilei, '                       # titlul mesajelor de dinainte de v51 (fara `ref`)
SUFIX_PROBA = '(probă)'

COLOANE = ('id', 'tip', 'nume', 'cerinta', 'surse', 'sectiuni', 'fereastra_ore', 'program', 'sistem', 'ordine', 'context', 'cerut_la',
           'rulare', 'creat', 'modificat')
_SELECT = 'SELECT %s FROM sabloane_stiri' % ', '.join(COLOANE)
_ORDINE = " ORDER BY CASE tip WHEN 'sablon' THEN 0 ELSE 1 END, ordine, creat, id"

# Campurile pe care le primesc POST si PUT, si cele pe care Torqa le poate retrimite odata cu obiectul intreg (citite doar: se ignora).
CAMPURI_CREARE = frozenset(('id', 'tip', 'nume', 'cerinta', 'surse', 'sectiuni', 'fereastra_ore', 'program', 'ordine', 'context'))
CAMPURI_PUT = frozenset(('nume', 'cerinta', 'surse', 'sectiuni', 'fereastra_ore', 'program', 'ordine', 'tip'))
CAMPURI_DOAR_CITIRE = frozenset(('id', 'sistem', 'context', 'cerut_la', 'rulare', 'creat', 'modificat'))
CAMPURI_RULARE = frozenset(('stare', 'masina', 'mesaj_id', 'eroare', 'surse'))
CAMPURI_STARE_SURSA = frozenset(('valoare', 'ok', 'articole', 'eroare'))

MESAJ_SISTEM_STERGERE = 'Sablonul sistem nu se sterge'


class EroareCorp(ValueError):
    """Corpul cererii e gresit: mesajul ajunge la client in 400."""


def _acum():
    return datetime.now(timezone.utc)


def _z(moment):
    return moment.strftime('%Y-%m-%dT%H:%M:%SZ')


def _moment(text):
    """ISO `...Z` (sau cu fus) -> datetime cu fus, sau None cand nu se poate citi."""
    if not isinstance(text, str):
        return None
    try:
        m = datetime.fromisoformat(text.replace('Z', '+00:00'))
    except ValueError:
        return None
    return m if m.tzinfo else m.replace(tzinfo=timezone.utc)


def _eroare(mesaj, cod, **extra):
    logger.warning('Stiri: %s %s -> %d: %s', request.method, request.path, cod, mesaj)
    return jsonify({'error': mesaj, **extra}), cod


def _baza_ocupata(f):
    """O baza blocata mai mult decat asteapta sqlite3 (5 s) da 503: clientul reincearca; orice alta eroare de baza ramane 500."""
    @functools.wraps(f)
    def decorat(*args, **kwargs):
        try:
            return f(*args, **kwargs)
        except sqlite3.OperationalError as e:
            if 'locked' not in str(e) and 'busy' not in str(e):
                raise
            return _eroare('Baza de date e ocupata, incearca din nou', 503)
    return decorat


# --------------------------------------------------------------------------- validare

def _text(v, camp, minim, maxim, control=True):
    if not isinstance(v, str):
        raise EroareCorp('%s trebuie sa fie un text' % camp)
    try:
        v.encode('utf-8')
    except UnicodeEncodeError:
        raise EroareCorp('%s: caractere nevalide' % camp) from None
    v = v.strip()
    if not minim <= len(v) <= maxim:
        raise EroareCorp('%s: %s' % (camp, 'intre %d si %d caractere' % (minim, maxim) if minim else 'cel mult %d caractere' % maxim))
    if control and RE_CONTROL.search(v):
        raise EroareCorp('%s: fara caractere de control' % camp)
    return v


def _intreg(v, camp, minim, maxim):
    if isinstance(v, bool) or not isinstance(v, int) or not minim <= v <= maxim:
        raise EroareCorp('%s trebuie sa fie un intreg intre %d si %d' % (camp, minim, maxim))
    return v


def _obiect_cu(v, camp, chei):
    """`v` trebuie sa fie un dict cu exact cheile permise (cele din `chei` care lipsesc se verifica de apelant)."""
    if not isinstance(v, dict):
        raise EroareCorp('%s trebuie sa fie un obiect' % camp)
    straine = sorted(set(v) - set(chei))
    if straine:
        raise EroareCorp('%s: camp necunoscut %s' % (camp, ', '.join(map(str, straine))))
    return v


def _url(v, camp):
    v = _text(v, camp, 1, SURSA_URL_MAX)
    if re.search(r'\s', v):
        raise EroareCorp('%s: un URL nu are spatii' % camp)
    try:
        p = urlsplit(v)
        gazda = p.hostname
    except ValueError:
        raise EroareCorp('%s: URL nevalid' % camp) from None
    if p.scheme not in ('http', 'https') or not gazda:
        raise EroareCorp('%s: URL http(s) nevalid' % camp)
    return v


def _nume(v):
    return _text(v, 'nume', 1, NUME_MAX)


def _cerinta(v):
    return _text(v, 'cerinta', 0, CERINTA_MAX, control=False)


def _tip(v):
    if v not in TIPURI:
        raise EroareCorp('tip: %s' % ' sau '.join(TIPURI))
    return v


def _surse(v, maxim=SURSE_MAX):
    if not isinstance(v, list) or len(v) > maxim:
        raise EroareCorp('surse trebuie sa fie o lista de cel mult %d surse' % maxim)
    iesire = []
    for i, s in enumerate(v):
        cale = 'surse[%d]' % i
        _obiect_cu(s, cale, ('tip', 'valoare', 'nume', 'grup', 'oprita'))
        if s.get('tip') not in TIPURI_SURSA or 'valoare' not in s:
            raise EroareCorp('%s: tip (%s) si valoare sunt obligatorii' % (cale, '|'.join(TIPURI_SURSA)))
        if s['tip'] == 'reddit':
            valoare = _text(s['valoare'], cale + '.valoare', 1, 40)
            if not RE_SUBREDDIT.fullmatch(valoare):
                raise EroareCorp('%s.valoare: numele subreddit-ului fara „r/”, 2-21 de caractere din [A-Za-z0-9_]' % cale)
        else:
            valoare = _url(s['valoare'], cale + '.valoare')
        sursa = {'tip': s['tip'], 'valoare': valoare}
        if s.get('nume') is not None:
            sursa['nume'] = _text(s['nume'], cale + '.nume', 1, SURSA_NUME_MAX)
        if s.get('grup') is not None:
            sursa['grup'] = _text(s['grup'], cale + '.grup', 1, SURSA_GRUP_MAX)
        if s.get('oprita') is not None:
            if not isinstance(s['oprita'], bool):
                raise EroareCorp('%s.oprita trebuie sa fie true sau false' % cale)
            if s['oprita']:
                sursa['oprita'] = True
        iesire.append(sursa)
    if len({(x['tip'], x['valoare'].lower()) for x in iesire}) != len(iesire):
        raise EroareCorp('surse: aceeasi sursa de doua ori')
    return iesire


def _surse_sistem(v):
    return _surse(v, SURSE_SISTEM_MAX)


def _stare_surse(v):
    """`surse` din PUT .../rulare: [{valoare, ok, articole?, eroare?}] -> lista validata. Ce a citit rulantul la rularea asta."""
    if not isinstance(v, list) or len(v) > SURSE_SISTEM_MAX:
        raise EroareCorp('surse trebuie sa fie o lista de cel mult %d surse' % SURSE_SISTEM_MAX)
    iesire = []
    for i, s in enumerate(v):
        cale = 'surse[%d]' % i
        _obiect_cu(s, cale, CAMPURI_STARE_SURSA)
        if not isinstance(s.get('ok'), bool):
            raise EroareCorp('%s.ok trebuie sa fie true sau false' % cale)
        x = {'valoare': _text(s.get('valoare'), cale + '.valoare', 1, SURSA_URL_MAX), 'ok': s['ok']}
        if s.get('articole') is not None:
            x['articole'] = _intreg(s['articole'], cale + '.articole', 0, 10 ** 5)
        if s.get('eroare') is not None:
            x['eroare'] = _text(s['eroare'], cale + '.eroare', 1, STARE_SURSA_EROARE_MAX, control=False)[:STARE_SURSA_EROARE_MAX]
        iesire.append(x)
    return iesire


def strange_surse(vechi, raport, la):
    """Starea surselor de pastrat in `rulare.surse`: {valoare: {la, ok, articole, eroare, ultima_ok}}. `ultima_ok` ramane de la rularea
    in care sursa a raspuns ultima oara, deci Torqa poate spune „nu raspunde din joi”. Sursele care nu apar in raport raman ca erau."""
    nou = {k: dict(v) for k, v in (vechi or {}).items() if isinstance(k, str) and isinstance(v, dict)}
    for s in raport:
        x = {'la': la, 'ok': s['ok'], 'articole': s.get('articole'), 'eroare': None if s['ok'] else s.get('eroare'),
             'ultima_ok': la if s['ok'] else (nou.get(s['valoare']) or {}).get('ultima_ok')}
        nou[s['valoare']] = x
    return nou


def _sectiuni(v):
    if not isinstance(v, list) or len(v) > SECTIUNI_MAX:
        raise EroareCorp('sectiuni trebuie sa fie o lista de cel mult %d sectiuni' % SECTIUNI_MAX)
    iesire = []
    for i, s in enumerate(v):
        cale = 'sectiuni[%d]' % i
        _obiect_cu(s, cale, ('titlu', 'max'))
        if 'titlu' not in s or 'max' not in s:
            raise EroareCorp('%s: titlu si max sunt obligatorii' % cale)
        iesire.append({'titlu': _text(s['titlu'], cale + '.titlu', 1, SECTIUNE_TITLU_MAX),
                       'max': _intreg(s['max'], cale + '.max', 1, SECTIUNE_ITEMI_MAX)})
    return iesire


def _fereastra(v):
    return _intreg(v, 'fereastra_ore', FEREASTRA_MIN, FEREASTRA_MAX)


def _program(v):
    if not isinstance(v, dict):
        raise EroareCorp('program trebuie sa fie un obiect')
    tip = v.get('tip')
    if tip == 'manual':
        _obiect_cu(v, 'program', ('tip',))
        return {'tip': 'manual'}
    if tip in ('zilnic', 'saptamanal'):
        _obiect_cu(v, 'program', ('tip', 'ora') + (('zi',) if tip == 'saptamanal' else ()))
        ora = v.get('ora')
        if not isinstance(ora, str) or not RE_ORA.fullmatch(ora):
            raise EroareCorp('program.ora: HH:MM')
        if tip == 'zilnic':
            return {'tip': 'zilnic', 'ora': ora}
        return {'tip': 'saptamanal', 'ora': ora, 'zi': _intreg(v.get('zi'), 'program.zi', 1, 7)}
    raise EroareCorp('program.tip: manual, zilnic sau saptamanal')


def _ordine(v):
    return _intreg(v, 'ordine', -ORDINE_MAX, ORDINE_MAX)


def _context(v):
    """None sau {sablon: id|None, zi: text|None}: de unde a fost cerut (sablonul deschis, ziua aleasa)."""
    if v is None:
        return None
    _obiect_cu(v, 'context', ('sablon', 'zi'))
    iesire = {}
    for camp in ('sablon', 'zi'):
        valoare = v.get(camp)
        iesire[camp] = None if valoare is None else _text(valoare, 'context.' + camp, 1, CONTEXT_TEXT_MAX)
    return iesire


def _stare_rulare(corp):
    """Corpul lui PUT .../rulare: {stare, masina?, mesaj_id?, eroare?} -> dictul de stocat (fara `la`)."""
    _obiect_cu(corp, 'corpul', CAMPURI_RULARE)
    if corp.get('stare') not in STARI_RULARE:
        raise EroareCorp('stare: %s' % ', '.join(STARI_RULARE))
    rulare = {'stare': corp['stare']}
    if corp.get('masina') is not None:
        rulare['masina'] = _text(corp['masina'], 'masina', 1, MASINA_MAX)
    elif 'masina' in corp:
        rulare['masina'] = None
    if 'mesaj_id' in corp:
        mesaj_id = corp['mesaj_id']
        if mesaj_id is None:
            rulare['mesaj_id'] = None
        elif isinstance(mesaj_id, str) and RE_MESAJ_ID.fullmatch(mesaj_id):
            rulare['mesaj_id'] = mesaj_id            # id-ul real al unui mesaj din fir e `m_<hex>`; contractul vorbea de intreg
        else:
            rulare['mesaj_id'] = _intreg(mesaj_id, 'mesaj_id', 0, 10 ** 12)
    if corp.get('eroare') is not None:
        rulare['eroare'] = _text(corp['eroare'], 'eroare', 1, EROARE_RULARE_MAX, control=False)
    elif 'eroare' in corp:
        rulare['eroare'] = None
    if corp.get('surse') is not None:
        rulare['surse'] = _stare_surse(corp['surse'])     # raportul; `pune_rulare` il strange peste starea veche
    return rulare


# --------------------------------------------------------------------------- citire

def _json_sau(text, implicit):
    try:
        v = json.loads(text) if text else implicit
    except (ValueError, RecursionError):
        return implicit
    return v if isinstance(v, type(implicit)) else implicit


def _din_rand(r):
    """Randul din baza -> obiectul API: JSON-urile decodate, `sistem` boolean."""
    return {'id': r['id'], 'tip': r['tip'], 'nume': r['nume'], 'cerinta': r['cerinta'],
            'surse': _json_sau(r['surse'], []), 'sectiuni': _json_sau(r['sectiuni'], []),
            'fereastra_ore': r['fereastra_ore'], 'program': _json_sau(r['program'], {'tip': 'manual'}) or {'tip': 'manual'},
            'sistem': bool(r['sistem']), 'ordine': r['ordine'],
            'context': _json_sau(r['context'], {}) if r['context'] else None,
            'cerut_la': r['cerut_la'], 'rulare': _json_sau(r['rulare'], {}),
            'creat': r['creat'], 'modificat': r['modificat']}


def _citeste(cursor, id_):
    r = cursor.execute(_SELECT + ' WHERE id = ?', (id_,)).fetchone()
    return _din_rand(r) if r is not None else None


def _json(v):
    return json.dumps(v, ensure_ascii=False, separators=(',', ':'))


# --------------------------------------------------------------------------- rute

@stiri_bp.route('/api/stiri/sabloane', methods=['GET'])
@login_required
@_baza_ocupata
def get_sabloane():
    conn = get_db()
    try:
        return jsonify({'sabloane': [_din_rand(r) for r in conn.execute(_SELECT + _ORDINE)]})
    finally:
        conn.close()


@stiri_bp.route('/api/stiri/sabloane', methods=['POST'])
@login_required
@_baza_ocupata
def create_sablon():
    data = get_json_or_400()
    try:
        _obiect_cu(data, 'corpul', CAMPURI_CREARE | CAMPURI_DOAR_CITIRE)
        id_ = data.get('id')
        if id_ is None:
            id_ = generate_uuid()
        elif not isinstance(id_, str) or not RE_ID.fullmatch(id_):
            raise EroareCorp('id trebuie sa aiba 1-40 de caractere din [a-z0-9_-]')
        valori = {
            'tip': _tip(data.get('tip', 'sablon')),
            'nume': _nume(data.get('nume')),
            'cerinta': _cerinta(data.get('cerinta', '')),
            'surse': _surse(data.get('surse', [])),
            'sectiuni': _sectiuni(data.get('sectiuni', [])),
            'fereastra_ore': _fereastra(data.get('fereastra_ore', 24)),
            'program': _program(data.get('program', {'tip': 'manual'})),
            'ordine': _ordine(data.get('ordine', 0)),
            'context': _context(data.get('context')),
        }
    except EroareCorp as e:
        return _eroare(str(e), 400)

    conn = get_db()
    try:
        cursor = conn.cursor()
        ocupat = id_ocupat(cursor, 'sabloane_stiri', id_)
        if ocupat:
            logger.warning('Stiri: POST %s -> 409: id existent', request.path)
            return ocupat
        acum = _z(_acum())
        try:
            cursor.execute(
                'INSERT INTO sabloane_stiri (id, tip, nume, cerinta, surse, sectiuni, fereastra_ore, program, sistem, ordine, context, '
                "cerut_la, rulare, creat, modificat) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, NULL, '{}', ?, ?)",
                (id_, valori['tip'], valori['nume'], valori['cerinta'], _json(valori['surse']), _json(valori['sectiuni']),
                 valori['fereastra_ore'], _json(valori['program']), valori['ordine'],
                 _json(valori['context']) if valori['context'] is not None else None, acum, acum))
            conn.commit()
        except sqlite3.IntegrityError:
            # Aceeasi cerere sosita a doua oara in paralel cu prima: pierde cursa si primeste 409, ca la liste.
            conn.rollback()
            return _eroare('Exista deja', 409, id=id_)
        return jsonify(_citeste(cursor, id_)), 201
    finally:
        conn.close()


@stiri_bp.route('/api/stiri/sabloane/<id_>', methods=['PUT'])
@login_required
@_baza_ocupata
def update_sablon(id_):
    data = get_json_or_400()
    try:
        _obiect_cu(data, 'corpul', CAMPURI_PUT | CAMPURI_DOAR_CITIRE)
    except EroareCorp as e:
        return _eroare(str(e), 400)
    conn = get_db()
    try:
        cursor = conn.cursor()
        cursor.execute('BEGIN IMMEDIATE')                 # citirea si scrierea in aceeasi tranzactie: doua PUT-uri nu se calca
        curent = _citeste(cursor, id_)
        if curent is None:
            conn.rollback()
            return _eroare('Sablon inexistent', 404)
        validatori = {'nume': _nume, 'cerinta': _cerinta, 'fereastra_ore': _fereastra, 'program': _program, 'ordine': _ordine,
                      'tip': _tip}
        if curent['sistem']:
            validatori['surse'] = _surse_sistem                       # editia zilei: sursele din Torqa (2026-12-13); sectiunile raman ale notei
        else:
            validatori.update(surse=_surse, sectiuni=_sectiuni)
        schimbari = {}
        try:
            for camp, validator in validatori.items():
                if camp in data:
                    valoare = validator(data[camp])
                    if valoare != curent[camp]:
                        schimbari[camp] = valoare
            if curent['sistem'] and 'tip' in data and data['tip'] != curent['tip']:
                raise EroareCorp('Sablonul sistem nu isi schimba tipul')
        except EroareCorp as e:
            conn.rollback()
            return _eroare(str(e), 400)
        if schimbari:
            coloane = {c: (_json(v) if c in ('surse', 'sectiuni', 'program') else v) for c, v in schimbari.items()}
            coloane['modificat'] = _z(_acum())
            # Numele coloanelor vin din dictionarul de validatori de mai sus, scris aici, nu din cerere.
            cursor.execute('UPDATE sabloane_stiri SET %s WHERE id = ?' % ', '.join('%s = ?' % c for c in coloane),
                           [*coloane.values(), id_])
        conn.commit()
        return jsonify(_citeste(cursor, id_))
    finally:
        conn.close()


@stiri_bp.route('/api/stiri/sabloane/<id_>', methods=['DELETE'])
@login_required
@_baza_ocupata
def delete_sablon(id_):
    conn = get_db()
    try:
        cursor = conn.cursor()
        # O singura instructiune: conditia `sistem = 0` si stergerea nu pot fi despartite de o alta cerere.
        cursor.execute('DELETE FROM sabloane_stiri WHERE id = ? AND sistem = 0', (id_,))
        sters = cursor.rowcount
        if sters:
            # v52: articolele sablonului pleaca odata cu el (aceeasi tranzactie), in afara de cele salvate (Read later) sau cu evidentieri: ale lui Ion, nu ale feedului.
            cursor.execute('DELETE FROM stiri_articole WHERE sablon = ? AND salvat IS NULL '
                           'AND NOT EXISTS (SELECT 1 FROM stiri_evidentieri e WHERE e.articol = stiri_articole.id)', (id_,))
        conn.commit()
        if sters:
            return '', 204
        ramas = cursor.execute('SELECT sistem FROM sabloane_stiri WHERE id = ?', (id_,)).fetchone()
        if ramas is None:
            return _eroare('Sablon inexistent', 404)
        return _eroare(MESAJ_SISTEM_STERGERE, 409)
    finally:
        conn.close()


@stiri_bp.route('/api/stiri/sabloane/<id_>/ruleaza', methods=['POST'])
@login_required
@_baza_ocupata
def ruleaza_sablon(id_):
    conn = get_db()
    try:
        cursor = conn.cursor()
        cursor.execute('BEGIN IMMEDIATE')
        curent = _citeste(cursor, id_)
        if curent is None:
            conn.rollback()
            return _eroare('Sablon inexistent', 404)
        acum = _acum()
        rulare = curent['rulare']
        la = _moment(rulare.get('la'))
        if rulare.get('stare') == 'lucreaza' and la is not None and acum - la < RULARE_VECHIME_MAX:
            conn.rollback()
            return _eroare('Ruleaza deja', 409)
        noua = {'stare': 'asteapta', 'la': _z(acum)}
        if isinstance(rulare.get('surse'), dict):
            noua['surse'] = rulare['surse']                  # starea surselor trece peste rulari
        cursor.execute('UPDATE sabloane_stiri SET cerut_la = ?, rulare = ? WHERE id = ?', (_z(acum), _json(noua), id_))
        conn.commit()
        return jsonify(_citeste(cursor, id_))
    finally:
        conn.close()


@stiri_bp.route('/api/stiri/sabloane/<id_>/rulare', methods=['PUT'])
@login_required
@asistent._doar_masina
@_baza_ocupata
def pune_rulare(id_):
    data = get_json_or_400()
    try:
        rulare = _stare_rulare(data)
    except EroareCorp as e:
        return _eroare(str(e), 400)
    rulare['la'] = _z(_acum())
    raport = rulare.pop('surse', None)
    conn = get_db()
    try:
        cursor = conn.cursor()
        cursor.execute('BEGIN IMMEDIATE')                 # starea veche a surselor se citeste si se scrie in aceeasi tranzactie
        curent = _citeste(cursor, id_)
        if curent is None:
            conn.rollback()
            return _eroare('Sablon inexistent', 404)
        vechi = curent['rulare'].get('surse') if isinstance(curent['rulare'].get('surse'), dict) else {}
        surse = strange_surse(vechi, raport, rulare['la']) if raport is not None else vechi
        if surse:
            rulare['surse'] = surse
        cursor.execute('UPDATE sabloane_stiri SET rulare = ? WHERE id = ?', (_json(rulare), id_))
        conn.commit()
        return jsonify(_citeste(cursor, id_))
    finally:
        conn.close()


@stiri_bp.route('/api/stiri/rezultate', methods=['GET'])
@login_required
@_baza_ocupata
def get_rezultate():
    """Mesajele `rezultat` ale asistentului care apartin unui sablon: cele cu `ref` {tip: stiri, id: <sablon>} si, pentru rezultatele de dinainte
    de v51 (fara `ref`), cele al caror titlu incepe cu „Știrile zilei, ” (sablonul `stirile-zilei`). Cele „(probă)” nu intra. Cele mai noi
    intai. Detaliile (Markdown) raman la `GET /api/asistent/fir/<id>/detalii`."""
    sablon = request.args.get('sablon')
    if sablon is not None and not RE_ID.fullmatch(sablon):
        return _eroare('sablon: id nevalid', 400)
    brut_zile = request.args.get('zile')
    if brut_zile is None:
        zile = REZULTATE_ZILE_IMPLICIT
    elif re.fullmatch(r'[0-9]{1,3}', brut_zile) and 1 <= int(brut_zile) <= REZULTATE_ZILE_MAX:
        zile = int(brut_zile)
    else:
        return _eroare('zile: intreg intre 1 si %d' % REZULTATE_ZILE_MAX, 400)
    acum = _acum()
    limita = acum - timedelta(days=zile)
    # Prefiltrul pe `ts` e o comparatie de text, cu o zi in plus (un `ts` cu alt fus ar iesi gresit); fereastra exacta o taie bucla de mai jos.
    prag = _z(limita - timedelta(days=1))
    cu_detalii = asistent._ids_detalii()
    rezultate = []
    try:
        with asistent_fir.citire() as conn:
            randuri = asistent_fir._randuri(conn.execute(
                "SELECT rand, rev FROM asistent_fir WHERE cine = 'asistent' AND tip = 'rezultat' AND ts >= ? ORDER BY pos DESC", (prag,)))
    except sqlite3.OperationalError:
        raise
    except sqlite3.Error:
        logger.exception('Stiri: firul nu se poate citi')
        return _eroare('Eroare la citirea firului', 500)
    for r in randuri:
        titlu = r.get('titlu') if isinstance(r.get('titlu'), str) else ''
        if titlu.rstrip().endswith(SUFIX_PROBA):
            continue
        ref = r.get('ref') if isinstance(r.get('ref'), dict) else None
        if ref is not None:
            if ref.get('tip') != 'stiri':
                continue
            sablon_rand = ref.get('id')
        elif titlu.startswith(PREFIX_ZILNIC):
            sablon_rand = SABLON_STIRI_SISTEM
        else:
            continue
        if sablon is not None and sablon_rand != sablon:
            continue
        moment = _moment(r.get('ts'))
        if moment is None or moment < limita:
            continue
        rezultate.append({'id': r['id'], 'at': r.get('ts'), 'titlu': titlu, 'text': r.get('text') or '',
                          'has_detalii': r['id'] in cu_detalii, 'sablon': sablon_rand,
                          'loc': r['loc'] if r.get('loc') in asistent_loc.LOCURI else 'chat'})
        if len(rezultate) >= REZULTATE_MAX:
            break
    return jsonify({'rezultate': rezultate})


# --------------------------------------------------------------------------- stirile citite dintr-un rezultat (v53)

def _cheie_stire(v, camp='cheie'):
    if not isinstance(v, str) or not RE_CHEIE_STIRE.fullmatch(v):
        raise EroareCorp('%s: 1-80 de caractere din [a-z0-9/-]' % camp)
    return v


def _citita(data):
    """`citita` din corp (implicit true): true = pune „citita”, false = o scoate."""
    citita = data.get('citita', True)
    if not isinstance(citita, bool):
        raise EroareCorp('citita trebuie sa fie true sau false')
    return citita


def _corp_citite(campuri):
    """Corpul JSON ca dict cu doar `campuri`, sau (None, raspuns de eroare)."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return None, _eroare('Body JSON invalid sau lipsa', 400)
    try:
        _obiect_cu(data, 'corpul', campuri)
    except EroareCorp as e:
        return None, _eroare(str(e), 400)
    return data, None


def _rezultat_exista(conn, id_):
    """Id-ul e al unui mesaj `rezultat` din firul asistentului (rezultatul unui sablon de stiri nu are alta tabela)."""
    if not RE_MESAJ_ID.fullmatch(id_):
        return False
    r = conn.execute('SELECT tip FROM asistent_fir WHERE id = ?', (id_,)).fetchone()
    return r is not None and r['tip'] == 'rezultat'


def _aplica_citite(conn, id_, chei, citita):
    """Pune sau scoate „citita” pe `chei` ale rezultatului `id_`, intr-o tranzactie; intoarce cate randuri s-au schimbat, sau None cand rezultatul
    nu exista. Un rand deja in starea ceruta nu se atinge (momentul `la` ramane cel dintai)."""
    cursor = conn.cursor()
    cursor.execute('BEGIN IMMEDIATE')
    if not _rezultat_exista(conn, id_):
        conn.rollback()
        return None
    schimbate = 0
    if citita:
        la = _z(_acum())
        for cheie in chei:
            schimbate += cursor.execute('INSERT OR IGNORE INTO stiri_citite (rezultat, cheie, la) VALUES (?, ?, ?)', (id_, cheie, la)).rowcount
    else:
        for cheie in chei:
            schimbate += cursor.execute('DELETE FROM stiri_citite WHERE rezultat = ? AND cheie = ?', (id_, cheie)).rowcount
    conn.commit()
    return schimbate


@stiri_bp.route('/api/stiri/rezultate/<id_>/citite', methods=['GET'])
@login_required
@_baza_ocupata
def get_citite(id_):
    """Cheile stirilor citite dintr-un rezultat (`id` din `GET /api/stiri/rezultate`), in ordinea in care au fost citite:
    `{rezultat, citite: [cheie]}`. 404 daca rezultatul nu exista (sau a fost taiat din fir)."""
    conn = asistent_fir.conexiune()
    try:
        if not _rezultat_exista(conn, id_):
            return _eroare('Rezultat inexistent', 404)
        citite = [r['cheie'] for r in conn.execute('SELECT cheie FROM stiri_citite WHERE rezultat = ? ORDER BY la, cheie', (id_,))]
        return jsonify({'rezultat': id_, 'citite': citite})
    finally:
        conn.close()


@stiri_bp.route('/api/stiri/rezultate/<id_>/citite', methods=['PUT', 'PATCH'])
@login_required
@_baza_ocupata
def pune_citita(id_):
    """`{cheie, citita?}` (`citita` implicit true): pune sau scoate „citita” pe o stire. Idempotent: aceeasi valoare a doua oara nu schimba nimic
    (momentul citirii ramane cel dintai); a scoate o stire necitita e tot 200. Raspuns: `{rezultat, cheie, citita}`. 400 la corp sau cheie gresita
    (cheia: 1-80 de caractere din [a-z0-9/-]); 404 daca rezultatul nu exista."""
    data, eroare = _corp_citite(CAMPURI_CITITA)
    if eroare:
        return eroare
    try:
        cheie = _cheie_stire(data.get('cheie'))
        citita = _citita(data)
    except EroareCorp as e:
        return _eroare(str(e), 400)
    conn = asistent_fir.conexiune()
    try:
        if _aplica_citite(conn, id_, (cheie,), citita) is None:
            return _eroare('Rezultat inexistent', 404)
        return jsonify({'rezultat': id_, 'cheie': cheie, 'citita': citita})
    finally:
        conn.close()


@stiri_bp.route('/api/stiri/rezultate/<id_>/citite/lot', methods=['POST'])
@login_required
@_baza_ocupata
def pune_citite_lot(id_):
    """`{chei: [cheie], citita?}`: la fel ca `PUT .../citite`, pe 1-100 de chei deodata, intr-o singura tranzactie (o cheie gresita anuleaza tot lotul,
    cu 400). Cheile care se repeta in lista se numara o data. Raspuns: `{rezultat, marcate}`, `marcate` = cate stiri si-au schimbat starea (repetat: 0).
    404 daca rezultatul nu exista."""
    data, eroare = _corp_citite(CAMPURI_CITITE_LOT)
    if eroare:
        return eroare
    try:
        chei = data.get('chei')
        if not isinstance(chei, list) or not 1 <= len(chei) <= CITITE_LOT_MAX:
            raise EroareCorp('chei: lista de 1-%d de chei' % CITITE_LOT_MAX)
        chei = list(dict.fromkeys(_cheie_stire(c, 'chei[%d]' % i) for i, c in enumerate(chei)))
        citita = _citita(data)
    except EroareCorp as e:
        return _eroare(str(e), 400)
    conn = asistent_fir.conexiune()
    try:
        marcate = _aplica_citite(conn, id_, chei, citita)
        if marcate is None:
            return _eroare('Rezultat inexistent', 404)
        return jsonify({'rezultat': id_, 'marcate': marcate})
    finally:
        conn.close()
