# Marcajele (v54): o tabela generica `marcaje(tip, cheie, la, date)` pentru „lucruri pe care Ion le-a marcat” si vrea la fel pe telefon si pe PC.
# Primul tip: `vault-pin` (notele fixate in cititorul de vault din Torqa); urmatorul, `stire-later`. Decizia: docs/decizii/2026-12-11-marcaje-generice.md.
#
# Rute (toate cu `login_required`; tokenul de dispozitiv al Torqa le poate folosi pe toate, ca pe `citite`):
#   GET    /api/marcaje/<tip>        `{tip, marcaje: [{cheie, la, date}]}`, cele mai noi intai; un tip fara marcaje da lista goala (200)
#   PUT    /api/marcaje/<tip>        `{cheie, activ?, date?}` (PATCH la fel): pune (`activ` true, implicit) sau scoate (false) un marcaj -> `{tip, cheie, activ, la}`
#   POST   /api/marcaje/<tip>/lot    `{chei: [cheie], activ?}`: la fel pe 1-100 de chei, intr-o tranzactie -> `{tip, marcate}`
#
# `tip`: [a-z0-9-]{1,40}. `cheie`: 1-300 de caractere, fara caractere de control; serverul o tine opaca (cai de vault cu `/`, `.`, `_`, majuscule si
# diacritice; nu o normalizeaza, deci NFC si NFD sunt chei diferite). `date`: obiect JSON (sau null), cel mult 2048 de octeti serializat; `ordine`, daca
# exista, e un numar (ordonarea manuala vine mai tarziu: azi ordinea e `la`). `la`: ISO UTC cu milisecunde si `Z`.
#
# Repetarea unei cereri (retea proasta): a pune un marcaj deja pus nu schimba `la` (momentul dintai; marcajul nu sare in capul listei); `date` trimis
# a doua oara se rescrie, `date` lipsa lasa valoarea de dinainte, `date: null` o sterge; a scoate un marcaj care nu exista e tot 200; lotul repetat
# da `marcate: 0`.
#
# Eroarea are forma `{'error': text, 'code': cod}` (forma din restul API-ului, plus codul stabil): 400 cu `tip_invalid`, `cheie_invalid`,
# `date_invalid` sau `corp_invalid`; 503 `baza_ocupata` cand baza e blocata. Fiecare cerere esuata lasa un rand in log (ruta, status, cod; niciodata
# corpul cererii).

import functools
import json
import logging
import math
import re
import sqlite3
from datetime import datetime, timezone

from flask import Blueprint, jsonify, request

from database import get_db
from utils import login_required

logger = logging.getLogger('pif_dashboard')

marcaje_bp = Blueprint('marcaje', __name__)

RE_TIP = re.compile(r'[a-z0-9-]{1,40}')
RE_CONTROL = re.compile(r'[\x00-\x1f\x7f-\x9f]')
CHEIE_MAX = 300
DATE_MAX = 2048                                         # octeti, JSON serializat compact
LOT_MAX = 100
CAMPURI_PUT = frozenset(('cheie', 'activ', 'date'))
CAMPURI_LOT = frozenset(('chei', 'activ'))


class EroareCorp(ValueError):
    """Cererea e gresita: `cod` si mesajul ajung la client in 400."""

    def __init__(self, cod, mesaj):
        super().__init__(mesaj)
        self.cod = cod


def _acum():
    return datetime.now(timezone.utc)


def _z(moment):
    return moment.strftime('%Y-%m-%dT%H:%M:%S.') + '%03dZ' % (moment.microsecond // 1000)


def _eroare(cod, mesaj, status=400):
    logger.warning('Marcaje: %s %s -> %d %s', request.method, request.path, status, cod)
    return jsonify({'error': mesaj, 'code': cod}), status


def _baza_ocupata(f):
    """O baza blocata mai mult decat asteapta sqlite3 (5 s) da 503: clientul reincearca; orice alta eroare de baza ramane 500."""
    @functools.wraps(f)
    def decorat(*args, **kwargs):
        try:
            return f(*args, **kwargs)
        except sqlite3.OperationalError as e:
            if 'locked' not in str(e) and 'busy' not in str(e):
                raise
            return _eroare('baza_ocupata', 'Baza de date e ocupata, incearca din nou', 503)
    return decorat


# --------------------------------------------------------------------------- validare

def _tip(v):
    if not RE_TIP.fullmatch(v):
        raise EroareCorp('tip_invalid', 'tip: 1-40 de caractere din [a-z0-9-]')
    return v


def _cheie(v, camp='cheie'):
    if not isinstance(v, str):
        raise EroareCorp('cheie_invalid', '%s trebuie sa fie un text' % camp)
    try:
        v.encode('utf-8')
    except UnicodeEncodeError:
        raise EroareCorp('cheie_invalid', '%s: caractere nevalide' % camp) from None
    if not 1 <= len(v) <= CHEIE_MAX:
        raise EroareCorp('cheie_invalid', '%s: intre 1 si %d de caractere' % (camp, CHEIE_MAX))
    if RE_CONTROL.search(v):
        raise EroareCorp('cheie_invalid', '%s: fara caractere de control' % camp)
    return v


def _activ(data):
    activ = data.get('activ', True)
    if not isinstance(activ, bool):
        raise EroareCorp('corp_invalid', 'activ trebuie sa fie true sau false')
    return activ


def _date(v):
    """`date` din corp -> textul JSON compact de pus in baza (sau None pentru `null`)."""
    if v is None:
        return None
    if not isinstance(v, dict):
        raise EroareCorp('date_invalid', 'date trebuie sa fie un obiect JSON sau null')
    ordine = v.get('ordine')
    if 'ordine' in v and (isinstance(ordine, bool) or not isinstance(ordine, (int, float)) or not math.isfinite(ordine)):
        raise EroareCorp('date_invalid', 'date.ordine trebuie sa fie un numar')
    try:
        text = json.dumps(v, ensure_ascii=False, separators=(',', ':'), sort_keys=True, allow_nan=False)
        octeti = len(text.encode('utf-8'))
    except (ValueError, TypeError, RecursionError, UnicodeEncodeError):
        raise EroareCorp('date_invalid', 'date: nu se poate serializa ca JSON') from None
    if octeti > DATE_MAX:
        raise EroareCorp('date_invalid', 'date: cel mult %d de octeti' % DATE_MAX)
    return text


def _corp(campuri):
    """Corpul JSON ca dict cu doar `campuri` (campuri straine = 400)."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise EroareCorp('corp_invalid', 'Body JSON invalid sau lipsa')
    straine = sorted(set(data) - campuri)
    if straine:
        raise EroareCorp('corp_invalid', 'corpul: camp necunoscut %s' % ', '.join(map(str, straine)))
    return data


# --------------------------------------------------------------------------- baza

def _aplica(conn, tip, chei, activ, date=None, cu_date=False):
    """Pune sau scoate marcajele `chei` ale tipului `tip`, intr-o tranzactie; intoarce `(schimbate, la)`: cate randuri si-au schimbat starea si
    momentul marcajului (ultimei chei, pentru PUT). Un marcaj deja pus isi pastreaza `la`; `date` se rescrie doar cand cererea il poarta."""
    cursor = conn.cursor()
    cursor.execute('BEGIN IMMEDIATE')
    try:
        schimbate, la = 0, None
        if activ:
            acum = _z(_acum())
            for cheie in chei:
                if cursor.execute('INSERT OR IGNORE INTO marcaje (tip, cheie, la, date) VALUES (?, ?, ?, ?)', (tip, cheie, acum, date)).rowcount:
                    schimbate += 1
                elif cu_date:
                    cursor.execute('UPDATE marcaje SET date = ? WHERE tip = ? AND cheie = ? AND date IS NOT ?', (date, tip, cheie, date))
                rand = cursor.execute('SELECT la FROM marcaje WHERE tip = ? AND cheie = ?', (tip, cheie)).fetchone()
                la = rand['la']
        else:
            for cheie in chei:
                schimbate += cursor.execute('DELETE FROM marcaje WHERE tip = ? AND cheie = ?', (tip, cheie)).rowcount
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    return schimbate, la


@marcaje_bp.route('/api/marcaje/<tip>', methods=['GET'])
@login_required
@_baza_ocupata
def get_marcaje(tip):
    """Marcajele unui tip, cele mai noi intai (`la` descrescator, la egalitate dupa `cheie`): `{tip, marcaje: [{cheie, la, date}]}`.
    `date` e obiectul trimis la PUT, sau null. Un tip fara marcaje da lista goala; un tip cu forma gresita, 400 `tip_invalid`."""
    try:
        _tip(tip)
    except EroareCorp as e:
        return _eroare(e.cod, str(e))
    conn = get_db()
    try:
        randuri = conn.execute('SELECT cheie, la, date FROM marcaje WHERE tip = ? ORDER BY la DESC, cheie', (tip,)).fetchall()
    finally:
        conn.close()
    marcaje = []
    for r in randuri:
        try:
            date = json.loads(r['date']) if r['date'] is not None else None
        except ValueError:
            date = None                                  # un rand scris pe alta cale si stricat nu darama lista
        marcaje.append({'cheie': r['cheie'], 'la': r['la'], 'date': date})
    return jsonify({'tip': tip, 'marcaje': marcaje})


@marcaje_bp.route('/api/marcaje/<tip>', methods=['PUT', 'PATCH'])
@login_required
@_baza_ocupata
def pune_marcaj(tip):
    """`{cheie, activ?, date?}` (`activ` implicit true): pune sau scoate un marcaj. Idempotent: a pune un marcaj deja pus nu schimba `la`; a scoate
    unul care nu exista e tot 200. Raspuns: `{tip, cheie, activ, la}` (`la` = momentul marcajului, null cand e scos). 400 la tip, cheie, date sau corp gresit."""
    try:
        _tip(tip)
        data = _corp(CAMPURI_PUT)
        cheie = _cheie(data.get('cheie'))
        activ = _activ(data)
        date = _date(data.get('date'))
        cu_date = 'date' in data and activ                # la `activ: false` date se valideaza, dar nu se foloseste
    except EroareCorp as e:
        return _eroare(e.cod, str(e))
    conn = get_db()
    try:
        _, la = _aplica(conn, tip, (cheie,), activ, date, cu_date)
    finally:
        conn.close()
    return jsonify({'tip': tip, 'cheie': cheie, 'activ': activ, 'la': la if activ else None})


@marcaje_bp.route('/api/marcaje/<tip>/lot', methods=['POST'])
@login_required
@_baza_ocupata
def pune_marcaje_lot(tip):
    """`{chei: [cheie], activ?}`: la fel ca `PUT`, pe 1-100 de chei deodata, intr-o singura tranzactie (o cheie gresita anuleaza tot lotul, cu 400).
    Cheile care se repeta in lista se numara o data. Raspuns: `{tip, marcate}`, `marcate` = cate marcaje si-au schimbat starea (repetat: 0)."""
    try:
        _tip(tip)
        data = _corp(CAMPURI_LOT)
        chei = data.get('chei')
        if not isinstance(chei, list) or not 1 <= len(chei) <= LOT_MAX:
            raise EroareCorp('corp_invalid', 'chei: lista de 1-%d de chei' % LOT_MAX)
        chei = list(dict.fromkeys(_cheie(c, 'chei[%d]' % i) for i, c in enumerate(chei)))
        activ = _activ(data)
    except EroareCorp as e:
        return _eroare(e.cod, str(e))
    conn = get_db()
    try:
        marcate, _ = _aplica(conn, tip, chei, activ)
    finally:
        conn.close()
    return jsonify({'tip': tip, 'marcate': marcate})
