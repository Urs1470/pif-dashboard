# Actualizari Blueprint
# Butonul „Update now” din Torqa: Ion cere ACUM o rulare a unui job de pe PC-ul de job (colectorul de
# materiale, lotul de mailuri), fara sa-l roage pe Claude. Serverul doar tine cererea; o preia PC-ul
# de job (Knowledge `tools/asistent/actualizari.py`, chemat la un minut de `prezenta.py`), ruleaza
# jobul cu `pc-runner.py run <job>` si raporteaza rezultatul.
#
# Fluxul (o cerere pe sursa, deschisa cel mult una odata):
#   POST /api/actualizari/<sursa>        Torqa (dispozitiv sau sesiune): deschide cererea; a doua apasare
#                                        pe o cerere deschisa intoarce aceeasi cerere (200, `nou: false`).
#   GET  /api/actualizari                oricine autentificat: cererea deschisa si ultima terminata, pe sursa.
#   POST /api/actualizari/<uid>/preluat  doar masina (dispozitivul: 403): `asteapta` -> `ruleaza`.
#   POST /api/actualizari/<uid>/gata     doar masina: {rezultat: ok|fail, mesaj} -> `ultima`.
#
# DE CE UN FISIER SI NU O TABELA (ca outlook.py si materiale.py): starea e efemera si se reface la
# urmatoarea apasare; fara schema, fara migrare, fara backup. `uploads/actualizari/stare.json` se
# rescrie intreg si atomic, sub o blocare comuna celor 2 workeri gunicorn.
#
# Expirarea se aplica la fiecare citire si scriere: o cerere nepreluata in 10 minute (PC-ul de job
# oprit sau delogat) si una preluata, dar neterminata in 40 de minute devin `fail`, cu motivul. Un
# raport intarziat (`gata` pe uid-ul din `ultima`) castiga: rezultatul adevarat inlocuieste expirarea.

import contextlib
import json
import logging
import os
import re
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone

try:
    import fcntl
except ImportError:                               # Windows (dezvoltare)
    fcntl = None
    import msvcrt

from flask import Blueprint, g, jsonify, request

from utils import login_required, UPLOAD_FOLDER

logger = logging.getLogger('pif_dashboard')

actualizari_bp = Blueprint('actualizari', __name__)

DIR_ACTUALIZARI = os.path.join(UPLOAD_FOLDER, 'actualizari')
NUME_FISIER = 'stare.json'
NUME_BLOCARE = 'stare.lock'

# sursa -> jobul din Knowledge/tools/pc-jobs.json pe care il porneste PC-ul de job
SURSE = {'materiale': 'materiale', 'mail': 'mail-tasks'}
NEPRELUAT_MAX = timedelta(minutes=10)
NETERMINAT_MAX = timedelta(minutes=40)
MAX_MESAJ = 500
_RE_UID = re.compile(r'[0-9a-f]{12}')
_FIR = threading.Lock()


def _acum():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _din_iso(s):
    try:
        return datetime.strptime(s, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _cale(nume):
    return os.path.join(DIR_ACTUALIZARI, nume)


@contextlib.contextmanager
def _blocat():
    """Un singur scriitor: firul curent si celalalt worker gunicorn (fisier de blocare)."""
    os.makedirs(DIR_ACTUALIZARI, exist_ok=True)
    with _FIR:
        with open(_cale(NUME_BLOCARE), 'a+b') as fh:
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


def _goala():
    return {s: {'cerere': None, 'ultima': None} for s in SURSE}


def _citeste():
    """Starea de pe disc, completata cu sursele lipsa. Un fisier corupt se logheaza si se ia de la zero:
    starea e efemera, iar Torqa vede doar „nicio actualizare inca”."""
    try:
        with open(_cale(NUME_FISIER), 'r', encoding='utf-8') as fh:
            st = json.load(fh)
    except FileNotFoundError:
        return _goala()
    except (OSError, ValueError):
        logger.warning('Actualizari: stare.json nu se poate citi; pornesc de la zero', exc_info=True)
        return _goala()
    iesire = _goala()
    if isinstance(st, dict):
        for s in SURSE:
            v = st.get(s)
            if isinstance(v, dict):
                iesire[s]['cerere'] = v.get('cerere') if isinstance(v.get('cerere'), dict) else None
                iesire[s]['ultima'] = v.get('ultima') if isinstance(v.get('ultima'), dict) else None
    return iesire


def _scrie(st):
    """Fisier alaturat, fsync, apoi `os.replace`: nu ramane niciodata un stare.json taiat."""
    cale = _cale(NUME_FISIER)
    tmp = '%s.%s.tmp' % (cale, secrets.token_hex(3))
    try:
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(st, fh, ensure_ascii=False)
            fh.flush()
            os.fsync(fh.fileno())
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


def _inchide(st, sursa, rezultat, mesaj, acum):
    c = st[sursa]['cerere']
    st[sursa]['ultima'] = {'uid': c['uid'], 'sursa': sursa, 'cerut': c.get('cerut'), 'preluat': c.get('preluat'),
                           'terminat': _iso(acum), 'rezultat': rezultat, 'mesaj': mesaj}
    st[sursa]['cerere'] = None


def _expira(st, acum):
    """Inchide cu `fail` cererile uitate. Intoarce True daca a schimbat ceva."""
    schimbat = False
    for s in SURSE:
        c = st[s]['cerere']
        if not c:
            continue
        if c.get('stare') == 'ruleaza':
            preluat = _din_iso(c.get('preluat'))
            if preluat is None or acum - preluat > NETERMINAT_MAX:
                _inchide(st, s, 'fail', 'Rularea pe PC-ul de job n-a raportat in %d de minute.'
                         % (NETERMINAT_MAX.seconds // 60), acum)
                schimbat = True
        else:
            cerut = _din_iso(c.get('cerut'))
            if cerut is None or acum - cerut > NEPRELUAT_MAX:
                _inchide(st, s, 'fail', 'PC-ul de job n-a preluat cererea in %d minute (oprit, delogat sau fara retea).'
                         % (NEPRELUAT_MAX.seconds // 60), acum)
                schimbat = True
    return schimbat


def _vedere(st, acum):
    return {'acum': _iso(acum), 'surse': st}


def _doar_masina():
    if getattr(g, 'api_token_scope', None) == 'device':
        return jsonify({'error': 'doar PC-ul de job (tokenul de masina) preia si raporteaza o actualizare'}), 403
    return None


def _gaseste(st, uid):
    """(sursa, 'cerere'|'ultima') pentru uid, sau (None, None)."""
    for s in SURSE:
        for cheie in ('cerere', 'ultima'):
            v = st[s][cheie]
            if v and v.get('uid') == uid:
                return s, cheie
    return None, None


@actualizari_bp.route('/api/actualizari', methods=['GET'])
@login_required
def get_actualizari():
    """Cererea deschisa (`cerere`: asteapta|ruleaza) si ultima terminata (`ultima`: ok|fail), pe sursa,
    plus `acum` (ora serverului, UTC). Torqa il citeste la 10 s cat o cerere e deschisa; PC-ul de job, la un minut."""
    acum = _acum()
    try:
        with _blocat():
            st = _citeste()
            if _expira(st, acum):
                _scrie(st)
    except OSError:
        logger.exception('Actualizari: starea nu se poate citi sau scrie pe disc')
        return jsonify({'error': 'Eroare pe disc la citirea actualizarilor.'}), 500
    return jsonify(_vedere(st, acum))


@actualizari_bp.route('/api/actualizari/<sursa>', methods=['POST'])
@login_required
def post_cerere(sursa):
    """Deschide o cerere pentru `sursa` (materiale|mail). Idempotent cat e deschisa: aceeasi cerere, 200."""
    if sursa not in SURSE:
        return jsonify({'error': 'sursa necunoscuta: %s (sunt: %s)' % (sursa, ', '.join(SURSE))}), 404
    acum = _acum()
    try:
        with _blocat():
            st = _citeste()
            _expira(st, acum)
            nou = st[sursa]['cerere'] is None
            if nou:
                st[sursa]['cerere'] = {'uid': secrets.token_hex(6), 'sursa': sursa, 'job': SURSE[sursa],
                                       'stare': 'asteapta', 'cerut': _iso(acum), 'preluat': None}
            _scrie(st)
    except OSError:
        logger.exception('Actualizari: cererea nu se poate scrie pe disc')
        return jsonify({'error': 'Eroare pe disc la salvarea cererii.'}), 500
    return jsonify({'sursa': sursa, 'nou': nou, 'cerere': st[sursa]['cerere'], 'acum': _iso(acum)}), (201 if nou else 200)


@actualizari_bp.route('/api/actualizari/<uid>/preluat', methods=['POST'])
@login_required
def post_preluat(uid):
    """PC-ul de job ia cererea: `asteapta` -> `ruleaza`. 409 daca altcineva a luat-o deja sau s-a terminat."""
    refuz = _doar_masina()
    if refuz:
        return refuz
    if not _RE_UID.fullmatch(uid):
        return jsonify({'error': 'uid invalid'}), 400
    acum = _acum()
    try:
        with _blocat():
            st = _citeste()
            _expira(st, acum)
            sursa, cheie = _gaseste(st, uid)
            if sursa is None:
                _scrie(st)
                return jsonify({'error': 'cerere necunoscuta'}), 404
            if cheie == 'ultima' or st[sursa]['cerere'].get('stare') != 'asteapta':
                _scrie(st)
                return jsonify({'error': 'cererea e deja preluata sau terminata'}), 409
            st[sursa]['cerere'].update(stare='ruleaza', preluat=_iso(acum))
            _scrie(st)
    except OSError:
        logger.exception('Actualizari: preluarea nu se poate scrie pe disc')
        return jsonify({'error': 'Eroare pe disc la preluare.'}), 500
    return jsonify({'ok': True, 'cerere': st[sursa]['cerere']})


@actualizari_bp.route('/api/actualizari/<uid>/gata', methods=['POST'])
@login_required
def post_gata(uid):
    """Rezultatul rularii: {rezultat: ok|fail, mesaj}. Un raport intarziat pe o cerere deja expirata o rescrie."""
    refuz = _doar_masina()
    if refuz:
        return refuz
    if not _RE_UID.fullmatch(uid):
        return jsonify({'error': 'uid invalid'}), 400
    corp = request.get_json(silent=True)
    if not isinstance(corp, dict) or corp.get('rezultat') not in ('ok', 'fail'):
        return jsonify({'error': 'corpul cere {"rezultat": "ok"|"fail", "mesaj": text}'}), 400
    mesaj = corp.get('mesaj', '')
    if not isinstance(mesaj, str):
        return jsonify({'error': 'mesaj: trebuie sa fie text'}), 400
    mesaj = mesaj.strip()[:MAX_MESAJ]
    acum = _acum()
    try:
        with _blocat():
            st = _citeste()
            sursa, cheie = _gaseste(st, uid)       # inainte de expirare: raportul care vine la limita castiga
            if sursa is None:
                _expira(st, acum)
                _scrie(st)
                return jsonify({'error': 'cerere necunoscuta'}), 404
            if cheie == 'cerere':
                _inchide(st, sursa, corp['rezultat'], mesaj, acum)
            else:
                st[sursa]['ultima'].update(rezultat=corp['rezultat'], mesaj=mesaj, terminat=_iso(acum))
            _expira(st, acum)
            _scrie(st)
    except OSError:
        logger.exception('Actualizari: rezultatul nu se poate scrie pe disc')
        return jsonify({'error': 'Eroare pe disc la salvarea rezultatului.'}), 500
    return jsonify({'ok': True, 'ultima': st[sursa]['ultima']})
