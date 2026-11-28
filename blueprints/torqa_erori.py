# Erorile Torqa Blueprint
# Torqa (web si Android) trimite aici fiecare eroare necapturata, deduplicata pe amprenta (mesaj normalizat + primul
# cadru din stiva, calculata pe client); serverul tine cate o intrare pe amprenta, cu numar, prima si ultima aparitie,
# versiunile si platformele. Pe amprentele NOI, jobul din Knowledge (`tools/erori_torqa.py`) pune in coada lui Claude o
# lucrare „Repro: …” si marcheaza amprenta `in_reparat`; dimineata, briefului i se da numarul lor. Decizia:
# docs/decizii/2026-11-28-erori-torqa.md.
#
# DE CE UN FISIER SI NU O TABELA (tiparul `blueprints/sistem.py`, `materiale.py`): fara schema si fara migrare; datele
# sunt telemetrie care se reface singura (o eroare care mai apare isi face din nou intrarea). Pe disc, sub
# `<uploads>/torqa-erori/`:
#   erori.json    {amprenta: intrarea}, scris atomic, sub blocare (doi workeri nu scriu deodata)
#   erori.lock    doar pentru blocare
#
# Contractul v1:
#   POST /api/torqa/erori                  corp {v, fp, mesaj, frame?, versiune, ruta, platforma}; aplicatia (sesiune sau
#                                          token de dispozitiv). 200 {ok, nou, nr, redeschisa}. Validare STRICTA: camp in
#                                          plus sau gresit = 400 cu calea campului; corp peste MAX_CORP = 413; baza plina de
#                                          amprente deschise = 429. Limite pe token (sesiune / masina / dispozitiv):
#                                          cel mult 30 de raportari pe ora si 10 amprente NOI pe zi; peste = 429, fara scriere.
#                                          O amprenta `inchis` care reapare intr-o versiune nevazuta pana atunci revine `nou`
#                                          (`redeschisa: true`; istoricul in `inchideri`, `redeschideri`, `redeschisa_la`).
#   GET  /api/torqa/erori[?stare=<s>]      lista, pentru job si brief; NU si tokenul de dispozitiv (utils.py).
#   POST /api/torqa/erori/<fp>/stare       corp {stare, job?}; doar masina (jobul din Knowledge). `in_reparat` cere `job`.
#
# Ce NU intra aici: titluri de taskuri, notite, text liber al lui Ion. Clientul trunchiaza mesajul si scoate ce seamana a
# continut; serverul refuza oricum mesajul peste 300 de caractere sau cu caractere de control, iar corpul peste 4 KiB.

import contextlib
import json
import logging
import os
import re
import secrets
import threading
import time
from datetime import datetime, timezone

try:
    import fcntl
except ImportError:                               # Windows
    fcntl = None
    import msvcrt

from flask import Blueprint, jsonify, request

from ratelimit import LimitaIncercari
from utils import login_required, UPLOAD_FOLDER

logger = logging.getLogger('pif_dashboard')

torqa_erori_bp = Blueprint('torqa_erori', __name__)

DIR_ERORI = os.path.join(UPLOAD_FOLDER, 'torqa-erori')
FISIER_DATE = 'erori.json'
FISIER_BLOCARE = 'erori.lock'

MAX_CORP = 4096
MAX_MESAJ = 300
MAX_FRAME = 200
MAX_RUTA = 120
MAX_VERSIUNE = 40
MAX_VERSIUNI = 10                  # pe amprenta: ultimele 10 versiuni vazute
MAX_AMPRENTE = 500                 # intrari totale; la plin, se scoate cea mai veche `inchis`
STARI = ('nou', 'in_reparat', 'inchis')
PLATFORME = ('web', 'android', 'electron', 'ios')
MAX_RAPORTARI_ORA = 30             # pe token: un token furat nu poate umple fisierul si nici sloturile jobului
MAX_AMPRENTE_NOI_ZI = 10           # pe token

_RE_FP = re.compile(r'[0-9a-f]{16}')
_RE_VERSIUNE = re.compile(r'[0-9A-Za-z][0-9A-Za-z._+-]*')
_RE_JOB = re.compile(r'[0-9A-Za-z_-]{1,40}')
_RE_CONTROL = re.compile(r'[\x00-\x1f\x7f]')

CAMPURI_RAPORT = frozenset(('v', 'fp', 'mesaj', 'frame', 'versiune', 'ruta', 'platforma'))
CAMPURI_STARE = frozenset(('stare', 'job'))


class _LimitaPeFisier(LimitaIncercari):
    """Facilitatea din `ratelimit.py` (SQLite, comuna workerilor, peste redeploy), cu fisierul ei: doua limite cu ferestre diferite nu pot
    imparti unul (fiecare incercare sterge intrarile expirate dupa fereastra ei) si nici fisierul limitei de PIN."""

    def __init__(self, limita, fereastra, sufix):
        super().__init__(limita, fereastra)
        self._sufix = sufix

    @property
    def cale(self):
        from ratelimit import cale_implicita
        return cale_implicita() + self._sufix


limita_raport = _LimitaPeFisier(MAX_RAPORTARI_ORA, 3600, '.erori-raport')
limita_noi = _LimitaPeFisier(MAX_AMPRENTE_NOI_ZI, 86400, '.erori-noi')


def _cheie_token():
    from flask import g
    return 'erori:%s' % (getattr(g, 'api_token_scope', None) or 'sesiune')


class EroareCorp(ValueError):
    """Corpul nu respecta contractul; mesajul spune calea campului."""


def _acum():
    return datetime.now(timezone.utc)


def _iso(d):
    return d.strftime('%Y-%m-%dT%H:%M:%SZ')


def _cale(nume):
    return os.path.join(DIR_ERORI, nume)


# --------------------------------------------------------------------------- stocarea

_FIR = threading.Lock()


@contextlib.contextmanager
def _blocat():
    """Un singur scriitor pe `erori.json`: firul curent (threading) si celelalte procese (gunicorn are 2 workeri)
    printr-un fisier de blocare. Citirea nu se blocheaza: fisierul se inlocuieste atomic."""
    os.makedirs(DIR_ERORI, exist_ok=True)
    with _FIR:
        with open(_cale(FISIER_BLOCARE), 'a+b') as fh:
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


def _citeste():
    """{amprenta: intrare}. Un fisier lipsa e gol; unul stricat se logheaza si se trateaza ca gol (telemetria se reface)."""
    try:
        with open(_cale(FISIER_DATE), 'rb') as fh:
            date = json.loads(fh.read().decode('utf-8'))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        logger.warning('torqa-erori: %s nu se poate citi; il tratez ca gol', _cale(FISIER_DATE))
        return {}
    return date if isinstance(date, dict) else {}


def _scrie(date):
    """Fisier alaturat, fsync, apoi `os.replace`: un cititor vede ori fisierul vechi, ori pe cel nou."""
    os.makedirs(DIR_ERORI, exist_ok=True)
    cale = _cale(FISIER_DATE)
    tmp = '%s.%s.tmp' % (cale, secrets.token_hex(3))
    try:
        with open(tmp, 'wb') as fh:
            fh.write(json.dumps(date, ensure_ascii=False, sort_keys=True).encode('utf-8'))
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


# --------------------------------------------------------------------------- validarea

def _obiect(v, cale, permise):
    if not isinstance(v, dict):
        raise EroareCorp('%s: trebuie sa fie obiect' % cale)
    for camp in v:
        if camp not in permise:
            raise EroareCorp('%s.%s: camp necunoscut' % (cale, camp))
    return v


def _text(obj, camp, maxim, nevid=True, optional=False):
    if camp not in obj:
        if optional:
            return None
        raise EroareCorp('%s: lipseste' % camp)
    v = obj[camp]
    if not isinstance(v, str):
        raise EroareCorp('%s: trebuie sa fie text' % camp)
    if len(v) > maxim:
        raise EroareCorp('%s: maximum %d de caractere' % (camp, maxim))
    if _RE_CONTROL.search(v):
        raise EroareCorp('%s: fara caractere de control' % camp)
    if nevid and not v.strip():
        raise EroareCorp('%s: nu poate fi gol' % camp)
    return v


def _valideaza_raport(corp):
    _obiect(corp, 'corp', CAMPURI_RAPORT)
    if corp.get('v') != 1 or isinstance(corp.get('v'), bool):
        raise EroareCorp('v: trebuie sa fie 1')
    fp = _text(corp, 'fp', 16)
    if not _RE_FP.fullmatch(fp):
        raise EroareCorp('fp: 16 caractere hexazecimale mici')
    versiune = _text(corp, 'versiune', MAX_VERSIUNE)
    if not _RE_VERSIUNE.fullmatch(versiune):
        raise EroareCorp('versiune: litere, cifre si . _ + - (ex. 19.1.0+torqa.1173)')
    if corp.get('platforma') not in PLATFORME:
        raise EroareCorp('platforma: una din %s' % '|'.join(PLATFORME))
    return {
        'fp': fp,
        'mesaj': _text(corp, 'mesaj', MAX_MESAJ).strip(),
        'frame': (_text(corp, 'frame', MAX_FRAME, nevid=False, optional=True) or '').strip(),
        'versiune': versiune,
        'ruta': _text(corp, 'ruta', MAX_RUTA).strip(),
        'platforma': corp['platforma'],
    }


def _valideaza_stare(corp):
    _obiect(corp, 'corp', CAMPURI_STARE)
    stare = corp.get('stare')
    if not isinstance(stare, str) or stare not in STARI:
        raise EroareCorp('stare: una din %s' % '|'.join(STARI))
    job = None
    if 'job' in corp:
        job = corp['job']
        if not isinstance(job, str) or not _RE_JOB.fullmatch(job):
            raise EroareCorp('job: 1-40 de caractere din A-Z a-z 0-9 _ -')
    if stare == 'in_reparat' and job is None:
        raise EroareCorp('job: lipseste (obligatoriu la in_reparat)')
    return stare, job


def _corp_json(maxim):
    """Corpul JSON sau un (raspuns, cod) de eroare. 413 dupa Content-Length si dupa octetii cititi."""
    if request.content_length is not None and request.content_length > maxim:
        return None, (jsonify({'error': 'corpul trece de %d de octeti' % maxim}), 413)
    brut = request.get_data(cache=False)
    if len(brut) > maxim:
        return None, (jsonify({'error': 'corpul trece de %d de octeti' % maxim}), 413)
    try:
        return json.loads(brut.decode('utf-8')), None
    except (ValueError, UnicodeDecodeError):
        return None, (jsonify({'error': 'corpul nu e JSON valid'}), 400)


# --------------------------------------------------------------------------- rutele

def _public(intrare):
    out = {k: intrare.get(k) for k in ('fp', 'mesaj', 'frame', 'ruta', 'platforme', 'versiuni', 'nr', 'prima', 'ultima',
                                       'stare', 'job', 'job_la', 'inchis_la', 'redeschisa_la')}
    out['inchideri'] = int(intrare.get('inchideri') or 0)
    out['redeschideri'] = int(intrare.get('redeschideri') or 0)
    return out


@torqa_erori_bp.route('/api/torqa/erori', methods=['POST'])
@login_required
def erori_raport():
    corp, eroare = _corp_json(MAX_CORP)
    if eroare:
        return eroare
    try:
        r = _valideaza_raport(corp)
    except EroareCorp as e:
        return jsonify({'error': str(e)}), 400
    cheie = _cheie_token()
    if not limita_raport.permite(cheie):
        return jsonify({'error': 'prea multe raportari (%d pe ora pentru acest token)' % MAX_RAPORTARI_ORA}), 429
    acum = _iso(_acum())
    with _blocat():
        date = _citeste()
        intrare = date.get(r['fp'])
        nou = intrare is None
        redeschisa = False
        if nou:
            if not limita_noi.permite(cheie):
                return jsonify({'error': 'prea multe amprente noi (%d pe zi pentru acest token)' % MAX_AMPRENTE_NOI_ZI}), 429
            if len(date) >= MAX_AMPRENTE:
                inchise = [k for k, v in date.items() if isinstance(v, dict) and v.get('stare') == 'inchis']
                if not inchise:
                    return jsonify({'error': 'prea multe amprente deschise (%d); inchide-le sau asteapta jobul' % MAX_AMPRENTE}), 429
                date.pop(min(inchise, key=lambda k: date[k].get('ultima') or ''))
            intrare = {'fp': r['fp'], 'mesaj': r['mesaj'], 'frame': r['frame'], 'ruta': r['ruta'], 'platforme': [], 'versiuni': [],
                       'nr': 0, 'prima': acum, 'ultima': acum, 'stare': 'nou', 'job': None, 'job_la': None, 'inchis_la': None}
            date[r['fp']] = intrare
        elif intrare.get('stare') == 'inchis' and r['versiune'] not in (intrare.get('versiuni') or []):
            # a reaparut intr-o versiune pe care amprenta n-o mai avusese: reparatia n-a tinut (sau e alta cauza pe acelasi cadru). Jobul si
            # brieful o vad `nou`; jobul, `job` si `job_la` raman ca istorie (si ca numaratoare a plafonului pe zi).
            intrare['stare'] = 'nou'
            intrare['redeschideri'] = int(intrare.get('redeschideri') or 0) + 1
            intrare['redeschisa_la'] = acum
            redeschisa = True
        intrare['nr'] = int(intrare.get('nr') or 0) + 1
        intrare['ultima'] = acum
        if r['platforma'] not in intrare['platforme']:
            intrare['platforme'].append(r['platforma'])
        if r['versiune'] in intrare['versiuni']:
            intrare['versiuni'].remove(r['versiune'])
        intrare['versiuni'] = (intrare['versiuni'] + [r['versiune']])[-MAX_VERSIUNI:]
        _scrie(date)
        return jsonify({'ok': True, 'nou': nou, 'nr': intrare['nr'], 'redeschisa': redeschisa})


@torqa_erori_bp.route('/api/torqa/erori', methods=['GET'])
@login_required
def erori_lista():
    stare = request.args.get('stare')
    if stare is not None and stare not in STARI:
        return jsonify({'error': 'stare: una din %s' % '|'.join(STARI)}), 400
    date = _citeste()
    intrari = [v for v in date.values() if isinstance(v, dict)]
    numarate = {s: sum(1 for v in intrari if v.get('stare') == s) for s in STARI}
    if stare:
        intrari = [v for v in intrari if v.get('stare') == stare]
    intrari.sort(key=lambda v: (v.get('prima') or '', v.get('fp') or ''))
    return jsonify({'v': 1, 'generat': _iso(_acum()), 'total': len(date), 'numarate': numarate,
                    'erori': [_public(v) for v in intrari]})


@torqa_erori_bp.route('/api/torqa/erori/<fp>/stare', methods=['POST'])
@login_required
def erori_stare(fp):
    if not _RE_FP.fullmatch(fp):
        return jsonify({'error': 'fp: 16 caractere hexazecimale mici'}), 400
    corp, eroare = _corp_json(1024)
    if eroare:
        return eroare
    try:
        stare, job = _valideaza_stare(corp)
    except EroareCorp as e:
        return jsonify({'error': str(e)}), 400
    acum = _iso(_acum())
    with _blocat():
        date = _citeste()
        intrare = date.get(fp)
        if not isinstance(intrare, dict):
            return jsonify({'error': 'amprenta necunoscuta'}), 404
        inainte = (intrare.get('stare'), intrare.get('job'))
        intrare['stare'] = stare
        if stare == 'nou':
            intrare['job'], intrare['job_la'], intrare['inchis_la'] = None, None, None
        elif stare == 'in_reparat':
            intrare['inchis_la'] = None
            if inainte != ('in_reparat', job):
                intrare['job'], intrare['job_la'] = job, acum
        else:                                                    # inchis: jobul si ora lui raman, ca istorie
            if job is not None:
                intrare['job'] = job
            if inainte[0] != 'inchis':
                intrare['inchis_la'] = acum
                intrare['inchideri'] = int(intrare.get('inchideri') or 0) + 1
        schimbat = inainte != (intrare['stare'], intrare['job'])
        if schimbat:
            _scrie(date)
        return jsonify({'ok': True, 'schimbat': schimbat, 'eroare': _public(intrare)})
