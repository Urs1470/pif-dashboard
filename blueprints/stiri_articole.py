# Articolele paginii News (v52): cititorul din Torqa. Un sablon de stiri (`sabloane_stiri`, tip `sablon`) e un FEED; rulantul din Knowledge
# (`tools/stiri_zilnic.py`) isi pune itemii adunati aici, iar Torqa tine pe server starea de citire, „Read later”, evidentierile cu nota si
# rezumatul cerut lui Torq. Decizia: docs/decizii/2026-12-10-reader-articole.md. Sabloanele si cererile raman in blueprints/stiri.py.
#
# Rute (toate cu `login_required`; tokenul de dispozitiv al Torqa le poate folosi pe toate, in afara de `POST /api/stiri/articole`):
#   POST   /api/stiri/articole                     DOAR masina/sesiune (dispozitivul: 403): preia articolele unui sablon (upsert dupa sablon + url)
#   GET    /api/stiri/articole                     lista paginata (`sablon`, `vedere`, `inainte`, `limita`) si `numar` pe tot depozitul
#   GET    /api/stiri/articole/<id>                articolul intreg: continut, rezumat, evidentieri
#   PATCH  /api/stiri/articole/<id>                {citit?, salvat?}: pune sau scoate momentul (PUT e acelasi lucru)
#   POST   /api/stiri/articole/citite              {sablon?, pana_la}: marcheaza citite articolele necitite pana la un moment
#   POST   /api/stiri/articole/<id>/evidentieri    {text, inainte?, dupa?, nota?}: 201 evidentierea
#   PATCH  /api/stiri/evidentieri/<id>             {nota}: schimba sau sterge nota (PUT e acelasi lucru)
#   DELETE /api/stiri/evidentieri/<id>             204
#   POST   /api/stiri/articole/<id>/rezuma         202 {mesaj_id}: cere lui Torq un rezumat (mesaj in firul asistentului, `loc: stiri`)
#
# Repetarea unei cereri (retea proasta): POST articole cu aceleasi articole = doar `actualizate` (nimic nu se dubleaza si citit/salvat/rezumat/
# evidentieri nu se ating); PATCH cu aceeasi valoare nu schimba nimic (momentul ramane cel dintai); `citite` repetat da `marcate: 0`; POST
# evidentieri cu acelasi text si acelasi context da evidentierea existenta (200, nu 201); DELETE evidentiere a doua oara: 404; `rezuma` cat
# cererea asteapta (sub 3 minute) da 202 cu ACELASI `mesaj_id`, fara mesaj nou.
#
# Eroarea are forma `{'error': text}` ca in restul API-ului; fiecare cerere esuata lasa un rand in log (ruta, status, motiv; niciodata corpul).

import base64
import binascii
import hashlib
import json
import logging
import re
import secrets
import sqlite3
from datetime import timedelta, timezone
from urllib.parse import urlsplit

from flask import Blueprint, jsonify, request, session

from blueprints import asistent, asistent_fir, stiri
from blueprints.stiri import EroareCorp, _baza_ocupata, _eroare, _moment, _obiect_cu, _z
from database import get_db
from utils import login_required

logger = logging.getLogger('pif_dashboard')

stiri_articole_bp = Blueprint('stiri_articole', __name__)

RE_ID_SABLON = stiri.RE_ID
RE_ID_ARTICOL = re.compile(r'a_[0-9a-f]{16}')
RE_ID_EVIDENTIERE = re.compile(r'e_[0-9a-f]{12}')
RE_ISO_Z = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z')
RE_CONTROL_TEXT = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')           # control, fara \n si \t (continutul are paragrafe)

VEDERI = ('necitite', 'toate', 'salvate', 'evidentiate')
TIPURI_SURSA = stiri.TIPURI_SURSA
ARTICOLE_MAX = 300                                    # articole pe un POST
CORP_MAX = 32 * 1024 * 1024                           # octeti; 300 x 20000 de caractere scapate \uXXXX incap cu rezerva
URL_MAX, TITLU_MAX, EXTRAS_MAX, CONTINUT_MAX = 600, 300, 400, 20000
SURSA_MAX, GRUP_MAX, AUTOR_MAX = 80, 80, 80
SCOR_MAX = 10 ** 9
LIMITA_IMPLICIT, LIMITA_MAX = 50, 100
PASTRARE_ZILE = 30                                    # un articol necitit de mai mult de atat, nesalvat si fara evidentieri, se sterge
EVIDENTIERE_MAX, NOTA_MAX, CONTEXT_MAX = 2000, 2000, 40
REZUMAT_ASTEPTARE = timedelta(minutes=3)              # o cerere de rezumat mai noua de atat nu se repeta
TITLU_REF_MAX = 140                                   # `ref.titlu` din firul asistentului

COLOANE_LISTA = ('id', 'sablon', 'grup', 'sursa', 'tip_sursa', 'url', 'titlu', 'extras', 'autor', 'publicat', 'adus', 'scor', 'comentarii',
                 'citit', 'salvat')
_SELECT_LISTA = ('SELECT %s, (COALESCE(a.rezumat, \'\') != \'\') AS are_rezumat, '
                 '(SELECT COUNT(*) FROM stiri_evidentieri e WHERE e.articol = a.id) AS nr_evidentieri, '
                 'COALESCE(a.publicat, a.adus) AS cheie FROM stiri_articole a' % ', '.join('a.' + c for c in COLOANE_LISTA))
_CHEIE = 'COALESCE(a.publicat, a.adus)'                # identic cu expresia indexului `idx_stiri_articole_data`
_FILTRE_VEDERE = {
    'necitite': 'a.citit IS NULL',
    'toate': None,
    'salvate': 'a.salvat IS NOT NULL',
    'evidentiate': 'EXISTS (SELECT 1 FROM stiri_evidentieri e WHERE e.articol = a.id)',
}
CAMPURI_POST = frozenset(('sablon', 'articole'))
CAMPURI_PATCH = frozenset(('citit', 'salvat'))
CAMPURI_CITITE = frozenset(('sablon', 'pana_la'))
CAMPURI_EVIDENTIERE = frozenset(('text', 'inainte', 'dupa', 'nota'))
CAMPURI_NOTA = frozenset(('nota',))


# --------------------------------------------------------------------------- validare

def _curat(v, maxim, minim=0, linii=True):
    """Text simplu dintr-un articol: sir fara caractere de control (cu \\n si \\t doar cand `linii`), fara \\r, fara spatii la capete, taiat la
    `maxim` (continutul mare al unei postari nu trebuie sa piarda articolul). None cand nu e text, nu se poate scrie ca UTF-8 sau iese mai scurt
    decat `minim`."""
    if not isinstance(v, str):
        return None
    try:
        v.encode('utf-8')
    except UnicodeEncodeError:
        return None
    v = v.replace('\r\n', '\n').replace('\r', '\n')
    v = RE_CONTROL_TEXT.sub(' ', v)
    if not linii:
        v = re.sub(r'\s+', ' ', v)
    v = v.strip()[:maxim].rstrip()
    return v if len(v) >= minim else None


def _url_articol(v):
    if not isinstance(v, str) or len(v) > URL_MAX or re.search(r'\s', v):
        return None
    try:
        p = urlsplit(v)
        gazda = p.hostname
    except ValueError:
        return None
    return v if p.scheme in ('http', 'https') and gazda else None


def _moment_z(v):
    """ISO cu fus -> `YYYY-MM-DDTHH:MM:SSZ` in UTC, sau None."""
    m = _moment(v) if isinstance(v, str) else None
    if m is None:
        return None
    try:
        return _z(m.astimezone(timezone.utc))
    except (ValueError, OverflowError):
        return None


def _intreg_sau_nul(v):
    """(valoare, bun): None sau un intreg (nu bool) in +-SCOR_MAX."""
    if v is None:
        return None, True
    if isinstance(v, bool) or not isinstance(v, int) or not -SCOR_MAX <= v <= SCOR_MAX:
        return None, False
    return v, True


def _articol_din_corp(a):
    """Un articol din corpul lui POST -> dict de inserat, sau None cand nu e valid (se sare si se numara la `ignorate`)."""
    if not isinstance(a, dict):
        return None
    url = _url_articol(a.get('url'))
    titlu = _curat(a.get('titlu'), TITLU_MAX, 1, linii=False)
    sursa = _curat(a.get('sursa'), SURSA_MAX, 1, linii=False)
    tip_sursa = a.get('tip_sursa')
    if url is None or titlu is None or sursa is None or tip_sursa not in TIPURI_SURSA:
        return None
    grup = _curat(a.get('grup', ''), GRUP_MAX, linii=False) if a.get('grup') is not None else ''
    extras = _curat(a.get('extras', ''), EXTRAS_MAX, linii=False) if a.get('extras') is not None else ''
    continut = _curat(a.get('continut', ''), CONTINUT_MAX) if a.get('continut') is not None else ''
    autor = _curat(a.get('autor'), AUTOR_MAX, 1, linii=False) if a.get('autor') is not None else None
    if grup is None or extras is None or continut is None or (a.get('autor') is not None and autor is None and a.get('autor') != ''):
        return None
    publicat = None
    if a.get('publicat') is not None:
        publicat = _moment_z(a['publicat'])
        if publicat is None:
            return None
    scor, bun_scor = _intreg_sau_nul(a.get('scor'))
    comentarii, bun_comentarii = _intreg_sau_nul(a.get('comentarii'))
    if not (bun_scor and bun_comentarii):
        return None
    return {'url': url, 'titlu': titlu, 'sursa': sursa, 'tip_sursa': tip_sursa, 'grup': grup, 'extras': extras, 'continut': continut,
            'autor': autor, 'publicat': publicat, 'scor': scor, 'comentarii': comentarii}


def _id_articol(sablon, url):
    return 'a_' + hashlib.sha1((sablon + '\n' + url).encode('utf-8')).hexdigest()[:16]


def _corp_obiect():
    """Corpul JSON ca dict, sau (None, raspuns de eroare)."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return None, _eroare('Body JSON invalid sau lipsa', 400)
    return data, None


def _bool(v, camp):
    if not isinstance(v, bool):
        raise EroareCorp('%s trebuie sa fie true sau false' % camp)
    return v


# --------------------------------------------------------------------------- citire

def _cursor_inainte(cheie, id_):
    brut = json.dumps([cheie, id_], separators=(',', ':')).encode('utf-8')
    return base64.urlsafe_b64encode(brut).decode('ascii').rstrip('=')


def _cursor_din_text(text):
    """Cursorul opac din pagina precedenta -> (cheie, id), sau EroareCorp."""
    try:
        brut = base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))
        cheie, id_ = json.loads(brut.decode('utf-8'))
    except (ValueError, TypeError, binascii.Error, UnicodeDecodeError):
        raise EroareCorp('inainte: cursor nevalid') from None
    if not (isinstance(cheie, str) and isinstance(id_, str) and RE_ISO_Z.fullmatch(cheie) and RE_ID_ARTICOL.fullmatch(id_)):
        raise EroareCorp('inainte: cursor nevalid')
    return cheie, id_


def _rand_lista(r):
    return {'id': r['id'], 'sablon': r['sablon'], 'grup': r['grup'], 'sursa': r['sursa'], 'tip_sursa': r['tip_sursa'], 'url': r['url'],
            'titlu': r['titlu'], 'extras': r['extras'], 'autor': r['autor'], 'publicat': r['publicat'], 'adus': r['adus'],
            'scor': r['scor'], 'comentarii': r['comentarii'], 'citit': r['citit'], 'salvat': r['salvat'],
            'are_rezumat': bool(r['are_rezumat']), 'evidentieri': r['nr_evidentieri']}


def _evidentiere(r):
    return {'id': r['id'], 'text': r['text'], 'inainte': r['inainte'], 'dupa': r['dupa'], 'nota': r['nota'],
            'creat': r['creat'], 'modificat': r['modificat']}


def _citeste_lista(cursor, id_):
    r = cursor.execute(_SELECT_LISTA + ' WHERE a.id = ?', (id_,)).fetchone()
    return _rand_lista(r) if r is not None else None


def _numara(cursor):
    """Numerele pe tot depozitul (nu pe pagina): necitite (total si pe sablon), salvate, articole cu cel putin o evidentiere. Fiecare sablon
    existent apare in `pe_sablon`, si cu 0; un sablon sters ale carui articole au ramas (salvate) apare doar cat are necitite."""
    pe_sablon = {r[0]: 0 for r in cursor.execute("SELECT id FROM sabloane_stiri WHERE tip = 'sablon'")}
    for sablon, cate in cursor.execute('SELECT sablon, COUNT(*) FROM stiri_articole WHERE citit IS NULL GROUP BY sablon'):
        pe_sablon[sablon] = cate
    return {'necitite': sum(pe_sablon.values()),
            'salvate': cursor.execute('SELECT COUNT(*) FROM stiri_articole WHERE salvat IS NOT NULL').fetchone()[0],
            'evidentiate': cursor.execute('SELECT COUNT(DISTINCT articol) FROM stiri_evidentieri').fetchone()[0],
            'pe_sablon': dict(sorted(pe_sablon.items()))}


# --------------------------------------------------------------------------- rute: articole

@stiri_articole_bp.route('/api/stiri/articole', methods=['POST'])
@login_required
@asistent._doar_masina
@_baza_ocupata
def post_articole():
    if request.content_length is not None and request.content_length > CORP_MAX:
        return _eroare('corp prea mare (maxim %d MB)' % (CORP_MAX // (1024 * 1024)), 413)
    data, eroare = _corp_obiect()
    if eroare:
        return eroare
    try:
        _obiect_cu(data, 'corpul', CAMPURI_POST)
        sablon = data.get('sablon')
        if not isinstance(sablon, str) or not RE_ID_SABLON.fullmatch(sablon):
            raise EroareCorp('sablon: id de 1-40 de caractere din [a-z0-9_-]')
        articole = data.get('articole')
        if not isinstance(articole, list) or len(articole) > ARTICOLE_MAX:
            raise EroareCorp('articole trebuie sa fie o lista de cel mult %d articole' % ARTICOLE_MAX)
    except EroareCorp as e:
        return _eroare(str(e), 400)

    acum = stiri._acum()
    adus = _z(acum)
    prag = _z(acum - timedelta(days=PASTRARE_ZILE))
    valide, ignorate = [], 0
    for a in articole:
        valid = _articol_din_corp(a)
        if valid is None:
            ignorate += 1
        else:
            valide.append(valid)

    conn = get_db()
    try:
        cursor = conn.cursor()
        cursor.execute('BEGIN IMMEDIATE')                          # cititul si scrisul unui articol in aceeasi tranzactie: doua POST-uri nu se calca
        if cursor.execute('SELECT 1 FROM sabloane_stiri WHERE id = ?', (sablon,)).fetchone() is None:
            conn.rollback()
            return _eroare('Sablon inexistent', 404)
        adaugate = actualizate = 0
        for a in valide:
            id_ = _id_articol(sablon, a['url'])
            existent = cursor.execute('SELECT LENGTH(continut) FROM stiri_articole WHERE id = ?', (id_,)).fetchone()
            if existent is None:
                cursor.execute(
                    'INSERT INTO stiri_articole (id, sablon, grup, sursa, tip_sursa, url, titlu, extras, continut, autor, publicat, adus, scor, comentarii) '
                    'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                    (id_, sablon, a['grup'], a['sursa'], a['tip_sursa'], a['url'], a['titlu'], a['extras'], a['continut'], a['autor'],
                     a['publicat'], adus, a['scor'], a['comentarii']))
                adaugate += 1
            else:
                # `continut` doar cand cel nou e mai lung (a doua trecere fara comentarii nu strica un fir citit cu ele); sursa, grupul si autorul vin
                # din ultima colectare (un nume de sursa corectat ajunge si pe randurile vechi); publicat, citit, salvat, rezumat si evidentierile nu se ating.
                cursor.execute(
                    'UPDATE stiri_articole SET titlu = ?, extras = ?, scor = ?, comentarii = ?, sursa = ?, grup = ?, autor = ?, '
                    'continut = CASE WHEN LENGTH(?) > LENGTH(continut) THEN ? ELSE continut END WHERE id = ?',
                    (a['titlu'], a['extras'], a['scor'], a['comentarii'], a['sursa'], a['grup'], a['autor'], a['continut'], a['continut'], id_))
                actualizate += 1
        sterse = cursor.execute(
            'DELETE FROM stiri_articole WHERE adus < ? AND salvat IS NULL '
            'AND NOT EXISTS (SELECT 1 FROM stiri_evidentieri e WHERE e.articol = stiri_articole.id)', (prag,)).rowcount
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        return _eroare('Articolele nu s-au putut scrie (conflict); reincearca', 409)
    finally:
        conn.close()
    if ignorate or sterse:
        logger.info('Stiri: POST articole sablon=%s: %d adaugate, %d actualizate, %d ignorate, %d sterse la retentie',
                    sablon, adaugate, actualizate, ignorate, sterse)
    return jsonify({'adaugate': adaugate, 'actualizate': actualizate, 'ignorate': ignorate})


@stiri_articole_bp.route('/api/stiri/articole', methods=['GET'])
@login_required
@_baza_ocupata
def get_articole():
    sablon = request.args.get('sablon')
    if sablon is not None and not RE_ID_SABLON.fullmatch(sablon):
        return _eroare('sablon: id nevalid', 400)
    vedere = request.args.get('vedere', 'necitite')
    if vedere not in VEDERI:
        return _eroare('vedere: %s' % ', '.join(VEDERI), 400)
    brut_limita = request.args.get('limita')
    if brut_limita is None:
        limita = LIMITA_IMPLICIT
    elif re.fullmatch(r'[0-9]{1,4}', brut_limita) and 1 <= int(brut_limita) <= LIMITA_MAX:
        limita = int(brut_limita)
    else:
        return _eroare('limita: intreg intre 1 si %d' % LIMITA_MAX, 400)
    cursor_cerut = None
    if request.args.get('inainte') is not None:
        try:
            cursor_cerut = _cursor_din_text(request.args['inainte'])
        except EroareCorp as e:
            return _eroare(str(e), 400)

    conditii, argumente = [], []
    if sablon is not None:
        conditii.append('a.sablon = ?')
        argumente.append(sablon)
    if _FILTRE_VEDERE[vedere]:
        conditii.append(_FILTRE_VEDERE[vedere])
    if cursor_cerut is not None:
        conditii.append('(%s, a.id) < (?, ?)' % _CHEIE)
        argumente.extend(cursor_cerut)
    sql = _SELECT_LISTA + (' WHERE ' + ' AND '.join(conditii) if conditii else '') + ' ORDER BY %s DESC, a.id DESC LIMIT ?' % _CHEIE
    conn = get_db()
    try:
        cursor = conn.cursor()
        randuri = cursor.execute(sql, [*argumente, limita + 1]).fetchall()
        urmator = None
        if len(randuri) > limita:
            randuri = randuri[:limita]
            urmator = _cursor_inainte(randuri[-1]['cheie'], randuri[-1]['id'])
        return jsonify({'articole': [_rand_lista(r) for r in randuri], 'urmator': urmator, 'numar': _numara(cursor)})
    finally:
        conn.close()


@stiri_articole_bp.route('/api/stiri/articole/<id_>', methods=['GET'])
@login_required
@_baza_ocupata
def get_articol(id_):
    if not RE_ID_ARTICOL.fullmatch(id_):
        return _eroare('Articol inexistent', 404)
    conn = get_db()
    try:
        cursor = conn.cursor()
        r = cursor.execute('SELECT continut, rezumat, rezumat_la, rezumat_mesaj FROM stiri_articole WHERE id = ?', (id_,)).fetchone()
        if r is None:
            return _eroare('Articol inexistent', 404)
        articol = _citeste_lista(cursor, id_)
        articol['continut'] = r['continut']
        articol['rezumat'] = r['rezumat']
        articol['rezumat_la'] = r['rezumat_la']
        articol['rezumat_cerut'] = r['rezumat_mesaj'] is not None and r['rezumat'] is None
        articol['evidentieri'] = [_evidentiere(e) for e in cursor.execute(
            'SELECT id, text, inainte, dupa, nota, creat, modificat FROM stiri_evidentieri WHERE articol = ? ORDER BY creat, rowid', (id_,))]
        return jsonify(articol)
    finally:
        conn.close()


@stiri_articole_bp.route('/api/stiri/articole/<id_>', methods=['PATCH', 'PUT'])
@login_required
@_baza_ocupata
def patch_articol(id_):
    data, eroare = _corp_obiect()
    if eroare:
        return eroare
    try:
        _obiect_cu(data, 'corpul', CAMPURI_PATCH)
        if not data:
            raise EroareCorp('corpul: citit sau salvat')
        dorit = {camp: _bool(data[camp], camp) for camp in ('citit', 'salvat') if camp in data}
    except EroareCorp as e:
        return _eroare(str(e), 400)
    if not RE_ID_ARTICOL.fullmatch(id_):
        return _eroare('Articol inexistent', 404)
    conn = get_db()
    try:
        cursor = conn.cursor()
        cursor.execute('BEGIN IMMEDIATE')
        curent = cursor.execute('SELECT citit, salvat FROM stiri_articole WHERE id = ?', (id_,)).fetchone()
        if curent is None:
            conn.rollback()
            return _eroare('Articol inexistent', 404)
        acum = _z(stiri._acum())
        schimbari = {}
        for camp, vrea in dorit.items():
            if vrea and curent[camp] is None:
                schimbari[camp] = acum
            elif not vrea and curent[camp] is not None:
                schimbari[camp] = None
        if schimbari:
            # Numele coloanelor vin din `dorit`, construit mai sus din doua chei fixe, nu din cerere.
            cursor.execute('UPDATE stiri_articole SET %s WHERE id = ?' % ', '.join('%s = ?' % c for c in schimbari), [*schimbari.values(), id_])
        conn.commit()
        return jsonify(_citeste_lista(cursor, id_))
    finally:
        conn.close()


@stiri_articole_bp.route('/api/stiri/articole/citite', methods=['POST'])
@login_required
@_baza_ocupata
def post_citite():
    data, eroare = _corp_obiect()
    if eroare:
        return eroare
    try:
        _obiect_cu(data, 'corpul', CAMPURI_CITITE)
        sablon = data.get('sablon')
        if sablon is not None and (not isinstance(sablon, str) or not RE_ID_SABLON.fullmatch(sablon)):
            raise EroareCorp('sablon: id de 1-40 de caractere din [a-z0-9_-]')
        pana_la = _moment_z(data.get('pana_la'))
        if pana_la is None:
            raise EroareCorp('pana_la: moment ISO 8601 (ex. 2026-12-10T08:00:00Z)')
    except EroareCorp as e:
        return _eroare(str(e), 400)
    conn = get_db()
    try:
        cursor = conn.cursor()
        sql = 'UPDATE stiri_articole SET citit = ? WHERE citit IS NULL AND COALESCE(publicat, adus) <= ?'
        argumente = [_z(stiri._acum()), pana_la]
        if sablon is not None:
            sql += ' AND sablon = ?'
            argumente.append(sablon)
        marcate = cursor.execute(sql, argumente).rowcount
        conn.commit()
        return jsonify({'marcate': marcate})
    finally:
        conn.close()


# --------------------------------------------------------------------------- rute: evidentieri

def _citeste_evidentiere(cursor, id_):
    r = cursor.execute('SELECT id, text, inainte, dupa, nota, creat, modificat FROM stiri_evidentieri WHERE id = ?', (id_,)).fetchone()
    return _evidentiere(r) if r is not None else None


def _nota(v):
    """None (sau text gol) -> None; altfel textul, cel mult NOTA_MAX; EroareCorp pentru restul."""
    if v is None:
        return None
    nota = _curat(v, 10 ** 9) if isinstance(v, str) else None
    if nota is None:
        raise EroareCorp('nota trebuie sa fie un text sau null')
    if len(nota) > NOTA_MAX:
        raise EroareCorp('nota: cel mult %d caractere' % NOTA_MAX)
    return nota or None


@stiri_articole_bp.route('/api/stiri/articole/<id_>/evidentieri', methods=['POST'])
@login_required
@_baza_ocupata
def post_evidentiere(id_):
    data, eroare = _corp_obiect()
    if eroare:
        return eroare
    try:
        _obiect_cu(data, 'corpul', CAMPURI_EVIDENTIERE)
        text = data.get('text')
        if not isinstance(text, str):
            raise EroareCorp('text trebuie sa fie un text')
        try:
            text.encode('utf-8')
        except UnicodeEncodeError:
            raise EroareCorp('text: caractere nevalide') from None
        text = RE_CONTROL_TEXT.sub(' ', text)               # textul selectat ramane exact (spatiile de la capete raman), doar fara control
        if not text.strip() or len(text) > EVIDENTIERE_MAX:
            raise EroareCorp('text: intre 1 si %d caractere' % EVIDENTIERE_MAX)
        contexte = {}
        for camp in ('inainte', 'dupa'):
            v = data.get(camp)
            if v is None:
                contexte[camp] = ''
            elif isinstance(v, str):
                try:
                    v.encode('utf-8')
                except UnicodeEncodeError:
                    raise EroareCorp('%s: caractere nevalide' % camp) from None
                v = RE_CONTROL_TEXT.sub(' ', v)
                # Contextul e un ajutor ca sa regasesti pasajul: mai lung decat trebuie se taie spre pasaj (ultimele caractere dinainte, primele de dupa).
                contexte[camp] = v[-CONTEXT_MAX:] if camp == 'inainte' else v[:CONTEXT_MAX]
            else:
                raise EroareCorp('%s trebuie sa fie un text' % camp)
        nota = _nota(data.get('nota'))
    except EroareCorp as e:
        return _eroare(str(e), 400)
    if not RE_ID_ARTICOL.fullmatch(id_):
        return _eroare('Articol inexistent', 404)
    conn = get_db()
    try:
        cursor = conn.cursor()
        cursor.execute('BEGIN IMMEDIATE')
        if cursor.execute('SELECT 1 FROM stiri_articole WHERE id = ?', (id_,)).fetchone() is None:
            conn.rollback()
            return _eroare('Articol inexistent', 404)
        acum = _z(stiri._acum())
        deja = cursor.execute('SELECT id, nota FROM stiri_evidentieri WHERE articol = ? AND text = ? AND inainte = ? AND dupa = ?',
                              (id_, text, contexte['inainte'], contexte['dupa'])).fetchone()
        if deja is not None:
            # Aceeasi selectie, aceeasi evidentiere (cererea repetata dupa un raspuns pierdut): ramane una; o nota noua intra doar peste una goala.
            if nota is not None and deja['nota'] is None:
                cursor.execute('UPDATE stiri_evidentieri SET nota = ?, modificat = ? WHERE id = ?', (nota, acum, deja['id']))
            conn.commit()
            return jsonify(_citeste_evidentiere(cursor, deja['id'])), 200
        id_nou = 'e_' + secrets.token_hex(6)
        cursor.execute('INSERT INTO stiri_evidentieri (id, articol, text, inainte, dupa, nota, creat, modificat) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                       (id_nou, id_, text, contexte['inainte'], contexte['dupa'], nota, acum, acum))
        conn.commit()
        return jsonify(_citeste_evidentiere(cursor, id_nou)), 201
    finally:
        conn.close()


@stiri_articole_bp.route('/api/stiri/evidentieri/<id_>', methods=['PATCH', 'PUT'])
@login_required
@_baza_ocupata
def patch_evidentiere(id_):
    data, eroare = _corp_obiect()
    if eroare:
        return eroare
    try:
        _obiect_cu(data, 'corpul', CAMPURI_NOTA)
        if 'nota' not in data:
            raise EroareCorp('corpul: nota (text sau null)')
        nota = _nota(data['nota'])
    except EroareCorp as e:
        return _eroare(str(e), 400)
    if not RE_ID_EVIDENTIERE.fullmatch(id_):
        return _eroare('Evidentiere inexistenta', 404)
    conn = get_db()
    try:
        cursor = conn.cursor()
        cursor.execute('BEGIN IMMEDIATE')
        curent = cursor.execute('SELECT nota FROM stiri_evidentieri WHERE id = ?', (id_,)).fetchone()
        if curent is None:
            conn.rollback()
            return _eroare('Evidentiere inexistenta', 404)
        if curent['nota'] != nota:
            cursor.execute('UPDATE stiri_evidentieri SET nota = ?, modificat = ? WHERE id = ?', (nota, _z(stiri._acum()), id_))
        conn.commit()
        return jsonify(_citeste_evidentiere(cursor, id_))
    finally:
        conn.close()


@stiri_articole_bp.route('/api/stiri/evidentieri/<id_>', methods=['DELETE'])
@login_required
@_baza_ocupata
def delete_evidentiere(id_):
    if not RE_ID_EVIDENTIERE.fullmatch(id_):
        return _eroare('Evidentiere inexistenta', 404)
    conn = get_db()
    try:
        cursor = conn.cursor()
        sters = cursor.execute('DELETE FROM stiri_evidentieri WHERE id = ?', (id_,)).rowcount
        conn.commit()
        if not sters:
            return _eroare('Evidentiere inexistenta', 404)
        return '', 204
    finally:
        conn.close()


# --------------------------------------------------------------------------- rute: rezumat

@stiri_articole_bp.route('/api/stiri/articole/<id_>/rezuma', methods=['POST'])
@login_required
@_baza_ocupata
def rezuma(id_):
    """Cere lui Torq un rezumat al articolului. Mesajul lui Ion intra in firul asistentului prin aceeasi magazie ca `POST /api/asistent/fir`
    (`asistent.pune_mesaj_ion`: aceeasi limita de 30 pe ora, acelasi rand `nou` pe care il preia conducatorul), cu `loc: stiri`, iar id-ul lui se
    pune in `rezumat_mesaj`, in ACEEASI tranzactie: nu exista un mesaj fara articolul care il asteapta. 202 {mesaj_id}; 409 cand exista deja un
    rezumat (`?din_nou=1` il cere iar si il goleste pana vine cel nou); cat o cerere asteapta (sub 3 minute) un nou apel intoarce acelasi `mesaj_id`."""
    din_nou = request.args.get('din_nou') in ('1', 'true')
    if not RE_ID_ARTICOL.fullmatch(id_):
        return _eroare('Articol inexistent', 404)
    acum = asistent._acum()
    via = 'sesiune' if 'authenticated' in session else ('dispozitiv' if asistent._este_dispozitiv() else 'masina')
    with asistent._fir_scriere() as fir:
        articol = fir.conn.execute('SELECT titlu, rezumat, rezumat_mesaj FROM stiri_articole WHERE id = ?', (id_,)).fetchone()
        if articol is None:
            return _eroare('Articol inexistent', 404)
        if articol['rezumat_mesaj'] is not None and articol['rezumat'] is None:
            cerut = asistent_fir.rand_dupa_id(fir.conn, articol['rezumat_mesaj'])
            moment = _moment(cerut.get('ts')) if cerut is not None else None
            if moment is not None and acum - moment < REZUMAT_ASTEPTARE:
                return jsonify({'mesaj_id': articol['rezumat_mesaj']}), 202
        elif articol['rezumat'] is not None and not din_nou:
            return _eroare('Articolul are deja rezumat (?din_nou=1 il cere iar)', 409)
        ref = {'tip': 'stiri-articol', 'id': id_, 'titlu': articol['titlu'][:TITLU_REF_MAX], 'sursa': None, 'masina': None, 'mod': 'discuta',
               'citat': None}
        rand, depasit = asistent.pune_mesaj_ion(fir, acum, 'Rezumă articolul: ' + articol['titlu'], ref, via, 'stiri')
        if depasit is not None:
            return depasit
        # Vechiul rezumat se goleste (la `din_nou`): `rezumat` gol + `rezumat_mesaj` pus inseamna „cerut, inca nescris", ca la prima cerere.
        fir.conn.execute('UPDATE stiri_articole SET rezumat_mesaj = ?, rezumat = NULL, rezumat_la = NULL WHERE id = ?', (rand['id'], id_))
    return jsonify({'mesaj_id': rand['id']}), 202
