# Calculatorul lui Torq si „Take over" din Torqa (contractul `/api/asistent` v1.12, decizia 2026-11-22-asistent-in-torqa.md, sectiunea v1.12)
# pif-dashboard e doar POSTA si CASIERUL: arata ultimul cadru din browserul lui Torq (scris de `proxy.py` din Knowledge, doar citit aici), da
# lui Ion biletul cu care telefonul se leaga de releu (`releu.py`) si porneste / opreste unitatea `browser-preluare.service`. Imaginea
# preluarii (ce vede si ce scrie Ion in pagina) NU trece pe aici: telefonul vorbeste direct cu releul, iar serverul nu are nicio ruta care
# primeste sau tine un cadru (regula 1 din contractul P6).
#
# Pe disc, sub `CALC_DIR` (`PIF_CALCULATOR_DIR`, implicit `~/.local/state/asistent/calculator`, drepturi 700):
#   cadru.jpg       ultimul cadru al lui Torq (scris de proxy; aici doar citit)
#   browser.json    {n, url, titlu, la, urma: [{la, text}]} (scris de proxy; aici doar citit, curatat la iesire)
#   preluare.json   starea preluarii {stare, id, origine, inceput, expira, ultima_predare}, atomic, 600, sub `calculator.lock`
#   bilet.json      biletul unic {sha256, preluare_id, expira, folosit}, atomic, 600; DOAR amprenta, niciodata biletul; `folosit` il pune releul
#   calculator.lock blocarea (fcntl) a scrierilor de mai sus: 2 workeri gunicorn x 16 de fire; nu se tine niciodata peste o comanda systemctl
#
# Cine are voie: toate rutele cer autentificare (sesiune sau Bearer). Rutele care pornesc, prelungesc sau opresc preluarea refuza tokenul de
# MASINA (`full`) cu 403: conducatorul nu poate porni singur o preluare (regula 2). Tokenul de dispozitiv (Torqa) si sesiunea trec.
# Erorile au forma depozitului, `{"error": text}`, plus `"eroare": <cod stabil>` (contractul numeste codurile: torq_lucreaza, deja_activ, ...).
#
# Retrimiterea: `preluare` a doua oara = 409 deja_activ (biletul pierdut se cere cu `preluare/bilet`); `preluare/bilet` mereu bilet nou, iar cel
# vechi nu mai e valabil; `predare` a doua oara cu acelasi motiv, la cel mult 10 minute dupa prima, da 200 cu aceeasi raspuns si `repetat: true`,
# fara mesaj nou; altfel, fara preluare in curs, 409 nu_e_preluare.

import contextlib
import hashlib
import json
import logging
import os
import re
import secrets
import subprocess
import threading
from datetime import datetime, timedelta, timezone
from functools import wraps

try:
    import fcntl
except ImportError:                               # Windows
    fcntl = None
    import msvcrt

from flask import Blueprint, Response, g, jsonify, request, session

from blueprints import asistent, asistent_fir
from blueprints.sistem import EroareCorp, _obiect
from utils import login_required

logger = logging.getLogger('pif_dashboard')

calculator_bp = Blueprint('calculator', __name__)

CALC_DIR = os.environ.get('PIF_CALCULATOR_DIR', '').strip() or os.path.join(os.path.expanduser('~'), '.local', 'state', 'asistent', 'calculator')
F_CADRU = 'cadru.jpg'
F_BROWSER = 'browser.json'
F_PRELUARE = 'preluare.json'
F_BILET = 'bilet.json'
F_BLOCARE = 'calculator.lock'

UNITATE = 'browser-preluare.service'
CALE_RELEU = '/releu/calculator'
PERMISIUNI = ('browser', 'files', 'shell', 'memory')

EXPIRA_PRELUARE_S = 15 * 60          # o preluare uitata se inchide singura
BILET_S = 60                         # un bilet se foloseste in cel mult un minut
TORQ_LUCREAZA_S = 15 * 60            # un mesaj al lui Ion `preluat` de mai putin de atat inseamna ca o tura ruleaza
CADRU_ACTIV_S = 30                   # `browser.activ`: cadrul are sub atatea secunde
REPETARE_PREDARE_S = 10 * 60         # cat timp o predare repetata intoarce raspunsul primei
URMA_MAX = 12                        # linii de urma in `GET calculator`
URMA_FIR = 6                         # linii de urma pe cardul inghetat din fir
TIMP_SYSTEMCTL_S = 10
MAX_CORP = 4 * 1024
MAX_JSON_BROWSER = 64 * 1024
MAX_URL, MAX_TITLU, MAX_LINIE_URMA = 2000, 300, 200

STARI = ('oprit', 'pornire', 'activ')
STARI_ACTIVE = ('pornire', 'activ')
MOTIVE = ('gata', 'renunt')
CAMPURI_PRELUARE = frozenset(('origine',))
CAMPURI_PREDARE = frozenset(('motiv', 'origine'))

TEXT_EXPIRARE = 'You left my browser without giving it back. Shall I go on?'
OPTIUNI_EXPIRARE = [{'id': 'go_on', 'eticheta': 'Go on'}, {'id': 'not_now', 'eticheta': 'Not now'}]
TEXT_CARD_INGHETAT = 'My browser, as I left it.'

_RE_ETICHETA_HOST = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?')
_RE_ORIGINE = re.compile(r'https://([a-z0-9.-]{1,253})(?::([0-9]{1,5}))?')


def preluare_permisa():
    """Take over e pornit pe server doar cu `PIF_CALCULATOR_PRELUARE=1`. Implicit oprit: recenzia din 2026-11-30 a gasit ca un proces cu uid-ul lui Torq
    isi poate face singur biletul, poate redeschide pipe-ul CDP prin /proc si poate schimba releul; pana cand releul, Brave-ul lui si biletul stau sub
    alt uid, rutele de preluare raspund 503 `preluare_oprita`, iar `capabilitati` nu spune `preluare` (Torqa nu arata Take over)."""
    return os.environ.get('PIF_CALCULATOR_PRELUARE') == '1'


# gazde pe care Take over nu le deschide niciodata: retele locale si nume fara domeniu (Torq alege originea; recenzia S2)
_GAZDE_INTERZISE = re.compile(r'(?:localhost|.*\.localhost|.*\.local|.*\.internal|.*\.lan|.*\.home\.arpa)')
_RE_MOMENT = re.compile(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z')


class EroareUnitate(Exception):
    """Unitatea `browser-preluare.service` nu s-a putut porni sau opri (systemctl lipseste, a pierdut timpul sau a iesit cu cod != 0)."""


# --------------------------------------------------------------------------- ceas, erori, acces

def _acum():
    return asistent._acum()


def _z(moment):
    return asistent._z(moment)


def _moment(v):
    """`2026-11-30T09:51:02Z` -> datetime cu fus, sau None (singurul format pe care il scrie acest modul)."""
    if not isinstance(v, str) or not _RE_MOMENT.fullmatch(v):
        return None
    try:
        return datetime.strptime(v, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _eroare(status, cod, mesaj):
    """Forma de eroare a depozitului (`error`) plus `eroare` = codul stabil din contract. Un rand de log pe cerere esuata: metoda, ruta, statusul si
    codul (corpul cererii nu se logheaza: poate purta o origine, iar biletul nu trece niciodata prin log)."""
    logger.warning('Calculator: %s %s -> %d %s', request.method, request.path, status, cod)
    raspuns = jsonify({'error': mesaj, 'eroare': cod})
    raspuns.status_code = status
    return raspuns


def _doar_ion(f):
    """Rutele de preluare: tokenul de MASINA (`full`) primeste 403, ca conducatorul sa nu poata porni o preluare. Sesiunea si tokenul de
    dispozitiv trec. Se pune SUB `login_required`, ca o cerere fara autentificare sa ramana 401."""
    @wraps(f)
    def decorat(*args, **kwargs):
        if 'authenticated' not in session and getattr(g, 'api_token_scope', None) == 'full':
            return _eroare(403, 'doar_ion', 'tokenul de masina nu are voie sa porneasca sau sa opreasca o preluare')
        return f(*args, **kwargs)
    return decorat


def _eroare_stocare():
    logger.exception('Calculator: stocarea a esuat')
    return _eroare(500, 'stocare', 'Eroare pe disc la salvarea preluarii.')


# --------------------------------------------------------------------------- discul

def _cale(nume):
    return os.path.join(CALC_DIR, nume)


def _dir():
    os.makedirs(CALC_DIR, mode=0o700, exist_ok=True)


def _scrie_atomic(nume, octeti):
    """Fisier alaturat (drepturi 600), fsync, apoi `os.replace`: un cititor vede ori fisierul vechi, ori pe cel nou."""
    _dir()
    cale = _cale(nume)
    tmp = '%s.%s.tmp' % (cale, secrets.token_hex(3))
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'wb') as fh:
            fh.write(octeti)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, cale)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _scrie_json(nume, obiect):
    _scrie_atomic(nume, json.dumps(obiect, ensure_ascii=False).encode('utf-8'))


def _citeste_json(nume, maxim=MAX_JSON_BROWSER):
    """Obiectul dintr-un fisier JSON al directorului, sau None cand lipseste, e prea mare ori nu e un obiect JSON. OSError (altul decat lipsa) se logheaza."""
    try:
        with open(_cale(nume), 'rb') as fh:
            brut = fh.read(maxim + 1)
    except FileNotFoundError:
        return None
    except OSError:
        logger.warning('Calculator: %s nu se poate citi', nume, exc_info=True)
        return None
    if len(brut) > maxim:
        logger.warning('Calculator: %s e prea mare; se ignora', nume)
        return None
    try:
        obiect = json.loads(brut.decode('utf-8'))
    except (UnicodeDecodeError, ValueError, RecursionError):
        logger.warning('Calculator: %s nu e JSON valid; se ignora', nume)
        return None
    return obiect if isinstance(obiect, dict) else None


def _sterge(nume):
    with contextlib.suppress(FileNotFoundError):
        os.remove(_cale(nume))


_FIRE = threading.Lock()


@contextlib.contextmanager
def _blocat():
    """Un singur scriitor pe fisierele preluarii: firele procesului (threading) si celelalte procese (2 workeri gunicorn) printr-un fisier de
    blocare. NU se imbrica (fcntl pe doua descriptori din acelasi proces s-ar bloca singur) si nu tine nicio comanda systemctl. Ordinea cu firul:
    intai blocarea asta, apoi tranzactia SQLite; invers nu se face nicaieri."""
    _dir()
    with _FIRE:
        fd = os.open(_cale(F_BLOCARE), os.O_RDWR | os.O_CREAT, 0o600)
        with os.fdopen(fd, 'r+b') as fh:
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


# --------------------------------------------------------------------------- unitatea systemd

def _unitate(actiune):
    """`systemctl --user <start|stop> --no-block browser-preluare.service`, fara shell, cu plafon de 10 s si cu magistrala de sesiune a
    utilizatorului (`XDG_RUNTIME_DIR`, `DBUS_SESSION_BUS_ADDRESS`; procesul gunicorn nu are sesiune de login). Ridica `EroareUnitate`. Aici o
    inlocuiesc testele: nicio proba nu cheama systemctl."""
    if actiune not in ('start', 'stop'):
        raise ValueError('actiune de unitate necunoscuta: %r' % (actiune,))
    if not hasattr(os, 'getuid'):
        raise EroareUnitate('platforma nu are systemd')
    uid = os.getuid()
    mediu = {'PATH': os.environ.get('PATH') or '/usr/bin:/bin', 'LANG': 'C',
             'XDG_RUNTIME_DIR': '/run/user/%d' % uid,
             'DBUS_SESSION_BUS_ADDRESS': 'unix:path=/run/user/%d/bus' % uid}
    try:
        rez = subprocess.run(['systemctl', '--user', actiune, '--no-block', UNITATE], env=mediu, shell=False, check=False,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=TIMP_SYSTEMCTL_S)
    except subprocess.TimeoutExpired:
        raise EroareUnitate('systemctl %s a depasit %d s' % (actiune, TIMP_SYSTEMCTL_S))
    except OSError as e:
        raise EroareUnitate('systemctl %s nu a pornit: %s' % (actiune, e))
    if rez.returncode != 0:
        detaliu = (rez.stderr or b'').decode('utf-8', 'replace').strip().replace('\n', ' ')[:200]
        raise EroareUnitate('systemctl %s: cod %d: %s' % (actiune, rez.returncode, detaliu))


def _opreste_unitatea_fara_zgomot():
    """Oprirea la expirare: starea e deja `oprit`, deci o eroare nu schimba raspunsul nimanui; se logheaza (biletul si originea nu sunt in mesaj)."""
    try:
        _unitate('stop')
    except EroareUnitate as e:
        logger.warning('Calculator: unitatea nu s-a putut opri la expirare: %s', e)


# --------------------------------------------------------------------------- starea preluarii

def _fara_preluare(ultima_predare=None):
    return {'stare': 'oprit', 'id': None, 'origine': None, 'inceput': None, 'expira': None, 'ultima_predare': ultima_predare}


def _incarca():
    """Starea din `preluare.json`; fisier lipsa sau ilizibil = `oprit` (doar acest modul il scrie, deci un fisier stricat nu poate ascunde o preluare)."""
    d = _citeste_json(F_PRELUARE)
    if d is None or d.get('stare') not in STARI:
        return _fara_preluare()
    st = _fara_preluare(d.get('ultima_predare') if isinstance(d.get('ultima_predare'), dict) else None)
    st.update(stare=d['stare'], id=d.get('id') if isinstance(d.get('id'), str) else None,
              origine=d.get('origine') if isinstance(d.get('origine'), str) else None,
              inceput=d.get('inceput') if isinstance(d.get('inceput'), str) else None,
              expira=d.get('expira') if isinstance(d.get('expira'), str) else None)
    if st['stare'] != 'oprit' and (st['id'] is None or _moment(st['expira']) is None):
        logger.warning('Calculator: preluare.json are o preluare fara id sau fara expirare; se socoteste oprita')
        return _fara_preluare(st['ultima_predare'])
    return st


def _activa(st):
    return st['stare'] in STARI_ACTIVE


def _expirata(st, acum):
    return _activa(st) and acum >= _moment(st['expira'])


def _vedere_preluare(st):
    """Forma din contract: `oprit` poarta doar `stare`; o preluare in curs, si `id`, `origine`, `inceput`, `expira`."""
    if not _activa(st):
        return {'stare': 'oprit'}
    return {'stare': st['stare'], 'id': st['id'], 'origine': st['origine'], 'inceput': st['inceput'], 'expira': st['expira']}


def _bilet_folosit(preluare_id):
    b = _citeste_json(F_BILET)
    return b is not None and b.get('preluare_id') == preluare_id and b.get('folosit') is True


def _scrie_preluare(st):
    _scrie_json(F_PRELUARE, st)


def _intrebarea_expirarii(fir, preluare_id, acum):
    """Mesajul `intrebare` al lui Torq la expirare, scris o singura data pe preluare: daca firul il are deja (o scriere anterioara a mesajului a
    reusit, dar starea n-a apucat sa treaca pe `oprit`), nu se mai scrie al doilea. Marcajul `calculator_preluare` nu iese in GET."""
    for r in asistent_fir.ale_asistentului(fir.conn):
        if r.get('calculator_preluare') == preluare_id and r.get('tip') == 'intrebare':
            return r['id']
    rand = {'id': asistent._id_mesaj(fir), 'ts': _z(acum), 'cine': 'asistent', 'tip': 'intrebare', 'titlu': None,
            'text': TEXT_EXPIRARE, 'sursa': None, 'item_id': None, 'task_id': None, 'link': None,
            'butoane': [], 'raspuns_la': None, 'stare': None, 'stare_detaliu': None, 'via': None,
            'optiuni': [dict(o) for o in OPTIUNI_EXPIRARE], 'masina': None, 'ref': None, 'raspuns': None, 'sugestii': [],
            'pasi': [], 'durata_s': None, 'calculator_preluare': preluare_id}
    fir.adauga(rand)
    return rand['id']


def _vedere():
    """Starea curenta a preluarii, cu doua treceri aplicate la prima citire care le vede:
    - expirarea (15 minute fara predare): UN mesaj `intrebare` al lui Torq in fir, starea `oprit`, biletul sters, apoi unitatea oprita (in afara blocarii);
    - `pornire` -> `activ`, cand releul a marcat biletul acestei preluari ca folosit (telefonul s-a legat).
    O eroare de stocare in aceste doua treceri nu strica citirea: se logheaza si se intoarce starea de dinainte (se reia la urmatoarea citire)."""
    st = _incarca()
    if not _activa(st):
        return st
    acum = _acum()
    if not _expirata(st, acum) and not (st['stare'] == 'pornire' and _bilet_folosit(st['id'])):
        return st
    opreste = False
    try:
        with _blocat():
            st = _incarca()
            acum = _acum()
            if not _activa(st):
                return st
            if _expirata(st, acum):
                with asistent._fir_scriere() as fir:
                    _intrebarea_expirarii(fir, st['id'], acum)
                st = _fara_preluare(st['ultima_predare'])
                _scrie_preluare(st)
                _sterge(F_BILET)
                opreste = True
            elif st['stare'] == 'pornire' and _bilet_folosit(st['id']):
                st['stare'] = 'activ'
                _scrie_preluare(st)
    except asistent._ERORI_STOCARE:
        logger.exception('Calculator: expirarea sau trecerea pe activ a esuat; se reia la urmatoarea citire')
        return _incarca()
    if opreste:
        _opreste_unitatea_fara_zgomot()
    return st


def preluare_activa():
    """Folosit de `GET /api/asistent/fir/noi`: True cat preluarea e `pornire` sau `activ`. Nu ridica niciodata (un fir care nu se citeste nu trebuie sa
    opreasca asistentul): o eroare se logheaza si raspunsul vine din ce se vede pe disc."""
    try:
        return _activa(_vedere())
    except Exception:
        logger.exception('Calculator: starea preluarii nu se poate citi')
        return False


# --------------------------------------------------------------------------- browserul lui Torq (citit)

def _text_curat(v, maxim):
    """Text fara caractere de control, taiat la `maxim` (paginile isi pun titlul si urma singure: nu intra nefiltrate in fir)."""
    if not isinstance(v, str):
        return None
    return ''.join(c if (ord(c) >= 32 and ord(c) != 127) else ' ' for c in v).strip()[:maxim]


def _stat_cadru():
    try:
        return os.stat(_cale(F_CADRU))
    except OSError:
        return None


def _citeste_browser():
    """Browserul lui Torq asa cum il arata `GET calculator` (cu `activ`), sau None cand `browser.json` lipseste sau nu e valid. `la` vine din fisier,
    iar fara el din data cadrului. `activ`: cadrul are sub 30 s (data fisierului, nu textul din `la`: nu depinde de fusul scris de proxy)."""
    d = _citeste_json(F_BROWSER)
    if d is None:
        return None
    n = d.get('n')
    if isinstance(n, bool) or not isinstance(n, int) or n < 0:
        return None
    url = _text_curat(d.get('url'), MAX_URL)
    if url is not None and not url.startswith(('http://', 'https://')):
        url = None                                  # `javascript:`, `data:` si restul: nu se afiseaza ca legatura
    stat = _stat_cadru()
    la = _text_curat(d.get('la'), 40) or (_z(datetime.fromtimestamp(stat.st_mtime, timezone.utc)) if stat else None)
    urma = []
    for x in d.get('urma') if isinstance(d.get('urma'), list) else []:
        if isinstance(x, str):
            x = {'text': x}
        text = _text_curat(x.get('text'), MAX_LINIE_URMA) if isinstance(x, dict) else None
        if text:
            urma.append({'la': _text_curat(x.get('la'), 40), 'text': text})
    activ = stat is not None and (_acum().timestamp() - stat.st_mtime) < CADRU_ACTIV_S
    return {'n': n, 'url': url, 'titlu': _text_curat(d.get('titlu'), MAX_TITLU), 'la': la, 'activ': bool(activ),
            'urma': urma[-URMA_MAX:]}


def cadru_inghetat(dupa):
    """Pentru cardul inghetat de la sfarsitul turei (asistent.py, `POST /fir/<id>/stare`): `(octeti JPEG, {url, titlu, urma <= 6})` daca `cadru.jpg` e mai
    nou decat `dupa` (datetime: preluarea mesajului lui Ion), altfel None. Un cadru ilizibil, prea mare sau care nu e JPEG da None (turei nu i se
    adauga nimic, dar nici nu cade)."""
    stat = _stat_cadru()
    if stat is None or stat.st_mtime <= dupa.timestamp() or stat.st_size > asistent.MAX_ATASAMENT:
        return None
    octeti = _citeste_cadru_brut()
    if octeti is None:
        return None
    b = _citeste_browser() or {}
    return octeti, {'url': b.get('url'), 'titlu': b.get('titlu'), 'urma': (b.get('urma') or [])[-URMA_FIR:]}


def _citeste_cadru_brut():
    try:
        with open(_cale(F_CADRU), 'rb') as fh:
            octeti = fh.read(asistent.MAX_ATASAMENT + 1)
    except FileNotFoundError:
        return None
    except OSError:
        logger.warning('Calculator: %s nu se poate citi', F_CADRU, exc_info=True)
        return None
    if len(octeti) > asistent.MAX_ATASAMENT or not octeti.startswith(b'\xff\xd8\xff'):
        return None
    return octeti


# --------------------------------------------------------------------------- biletul

def _bilet_nou(preluare_id, acum, origine=None):
    """Biletul unic: `secrets.token_urlsafe(32)` (43 de caractere). Pe disc: doar amprenta sha256 (nimeni care citeste fisierul nu poate folosi
    biletul), cu `folosit: false`; unul nou il inlocuieste pe cel vechi. Cu `origine` (https, deja validata), releul deschide la prima
    conexiune pagina site-ului pentru care se cere logarea, nu fila ramasa din sesiunea lui Torq. Intoarce (bilet, expira ISO)."""
    bilet = secrets.token_urlsafe(32)
    expira = _z(acum + timedelta(seconds=BILET_S))
    continut = {'sha256': hashlib.sha256(bilet.encode('ascii')).hexdigest(), 'preluare_id': preluare_id,
                'expira': expira, 'folosit': False}
    if origine:
        continut['origine'] = origine
    _scrie_json(F_BILET, continut)
    return bilet, expira


def _raspuns_bilet(st, bilet, expira, status):
    corp = {'preluare': _vedere_preluare(st), 'bilet': bilet, 'releu': CALE_RELEU, 'bilet_expira': expira}
    raspuns = jsonify(corp)
    raspuns.status_code = status
    raspuns.headers['Cache-Control'] = 'private, no-store'
    return raspuns


# --------------------------------------------------------------------------- corpuri

def _corp(campuri):
    corp, eroare = asistent._corp_json(MAX_CORP, gol_ok=True)
    if eroare:
        return None, eroare
    try:
        _obiect(corp, 'corpul', campuri)
        origine = _origine(corp)
    except EroareCorp as e:
        return None, _eroare(400, 'corp_invalid', str(e))
    return (corp, origine), None


def _origine(corp):
    """`origine` optionala: `https://host[:port]` (litere mici, fara cale), asa cum o da browserul; textul ajunge la conducator, deci alfabetul e
    inchis. Intoarce originea normalizata sau None."""
    v = corp.get('origine')
    if v is None:
        return None
    if not isinstance(v, str):
        raise EroareCorp('corpul.origine: trebuie sa fie text')
    m = _RE_ORIGINE.fullmatch(v.strip().lower().rstrip('/')) if len(v) <= 300 else None
    if m is None or not all(_RE_ETICHETA_HOST.fullmatch(e) for e in m.group(1).split('.')) or (m.group(2) and not 0 < int(m.group(2)) < 65536):
        raise EroareCorp('corpul.origine: https://host sau https://host:port')
    gazda = m.group(1)
    etichete = gazda.split('.')
    if len(etichete) < 2 or etichete[-1].isdigit() or _GAZDE_INTERZISE.fullmatch(gazda):
        # un IP (ultima eticheta numerica), un nume fara domeniu sau o retea locala: nu e un site pe care Ion sa se logheze
        raise EroareCorp('corpul.origine: un site public (https://nume.domeniu), nu o adresa locala sau un IP')
    return 'https://' + m.group(1) + (':' + m.group(2) if m.group(2) else '')


def _host(origine):
    return origine[len('https://'):].split(':')[0]


# --------------------------------------------------------------------------- rute

@calculator_bp.route('/api/asistent/calculator', methods=['GET'])
@login_required
def get_calculator():
    """Calculatorul lui Torq: ultimul cadru (`browser`, null fara el) si preluarea (`oprit|pornire|activ`). Sesiune sau orice Bearer valid, deci si
    conducatorul. La prima citire dupa 15 minute de preluare uitata starea trece pe `oprit` si apare intrebarea lui Torq (vezi `_vedere`)."""
    st = _vedere()
    raspuns = jsonify({'browser': _citeste_browser(), 'preluare': _vedere_preluare(st), 'permisiuni': list(PERMISIUNI)})
    raspuns.headers['Cache-Control'] = 'private, no-store'
    return raspuns


@calculator_bp.route('/api/asistent/calculator/cadru', methods=['GET'])
@login_required
def get_cadru():
    """Ultimul cadru al lui Torq, JPEG, cu `ETag: "<n>"` (n din `browser.json`) si `Cache-Control: private, no-store`; `If-None-Match` potrivit da 304;
    404 fara cadru. Doar citire: serverul nu primeste si nu tine cadre de la nimeni (nici ale preluarii, care trec doar telefon <-> releu)."""
    octeti = _citeste_cadru_brut()
    if octeti is None:
        return _eroare(404, 'fara_cadru', 'nu exista niciun cadru')
    stat = _stat_cadru()
    b = _citeste_json(F_BROWSER)
    n = b.get('n') if b is not None and isinstance(b.get('n'), int) and not isinstance(b.get('n'), bool) else None
    etag = '"%s"' % (n if n is not None else (stat.st_mtime_ns if stat else 0))
    if request.if_none_match.contains_weak(etag.strip('"')):
        raspuns = Response(status=304)
    else:
        raspuns = Response(octeti, mimetype='image/jpeg')
    raspuns.headers['ETag'] = etag
    raspuns.headers['Cache-Control'] = 'private, no-store'
    raspuns.headers['X-Content-Type-Options'] = 'nosniff'
    return raspuns


@calculator_bp.route('/api/asistent/calculator/preluare', methods=['POST'])
@login_required
@_doar_ion
def post_preluare():
    """„Take over": Ion preia browserul lui Torq. Corp `{origine?}`. 201 `{preluare, bilet, releu, bilet_expira}`. 409 `torq_lucreaza` cat un mesaj al lui Ion
    e `preluat` de sub 15 minute (o tura ruleaza), 409 `deja_activ`, 503 `releu_indisponibil` (unitatea nu porneste; starea se intoarce pe `oprit`)."""
    if not preluare_permisa():
        return _eroare(503, 'preluare_oprita', 'Take over e oprit pe server (PIF_CALCULATOR_PRELUARE)')
    cerere, eroare = _corp(CAMPURI_PRELUARE)
    if eroare:
        return eroare
    origine = cerere[1]
    try:
        st = _vedere()
        with _blocat():
            st = _incarca()
            if _activa(st):
                return _eroare(409, 'deja_activ', 'o preluare e deja in curs')
            acum = _acum()
            with asistent._fir_citire() as conn:
                preluate = asistent_fir.preluate_ion(conn)
            for r in preluate:
                de_la = _moment(r.get('preluat_la')) or _moment(r.get('ts'))
                if de_la is not None and acum - de_la < timedelta(seconds=TORQ_LUCREAZA_S):
                    return _eroare(409, 'torq_lucreaza', 'Torq lucreaza: preluarea se poate face dupa ce termina tura')
            st = _fara_preluare(st['ultima_predare'])
            st.update(stare='pornire', id='p_' + secrets.token_hex(6), origine=origine, inceput=_z(acum),
                      expira=_z(acum + timedelta(seconds=EXPIRA_PRELUARE_S)))
            bilet, bilet_expira = _bilet_nou(st['id'], acum, origine)
            _scrie_preluare(st)
    except asistent._ERORI_STOCARE:
        return _eroare_stocare()
    try:
        _unitate('start')
    except EroareUnitate as e:
        logger.warning('Calculator: unitatea nu a pornit: %s', e)
        with contextlib.suppress(asistent._ERORI_STOCARE):
            with _blocat():
                curent = _incarca()
                if curent['id'] == st['id'] and _activa(curent):
                    _scrie_preluare(_fara_preluare(curent['ultima_predare']))
                    _sterge(F_BILET)
        return _eroare(503, 'releu_indisponibil', 'releul nu porneste')
    return _raspuns_bilet(st, bilet, bilet_expira, 201)


@calculator_bp.route('/api/asistent/calculator/preluare/bilet', methods=['POST'])
@login_required
@_doar_ion
def post_bilet():
    """Bilet nou pentru reconectare, cat preluarea e `pornire|activ` (201, aceeasi forma ca la `preluare`; biletul nou il inlocuieste pe disc pe cel vechi,
    care nu mai e valabil). 409 `nu_e_preluare` altfel. Fara corp."""
    if not preluare_permisa():
        return _eroare(503, 'preluare_oprita', 'Take over e oprit pe server (PIF_CALCULATOR_PRELUARE)')
    try:
        _vedere()
        with _blocat():
            st = _incarca()
            if not _activa(st):
                return _eroare(409, 'nu_e_preluare', 'nu e nicio preluare in curs')
            bilet, bilet_expira = _bilet_nou(st['id'], _acum(), st.get('origine'))
    except asistent._ERORI_STOCARE:
        return _eroare_stocare()
    return _raspuns_bilet(st, bilet, bilet_expira, 201)


def _raspuns_predare(mesaj, repetat=False):
    corp = {'preluare': {'stare': 'oprit'}, 'mesaj': mesaj}
    if repetat:
        corp['repetat'] = True
    raspuns = jsonify(corp)
    raspuns.headers['Cache-Control'] = 'private, no-store'
    return raspuns


def _mesaj_dupa_id(id_):
    """Mesajul din fir in forma din contract, sau None cand nu mai e in fir (a cazut la plafon)."""
    if not id_:
        return None
    with asistent._fir_citire() as conn:
        r = asistent_fir.rand_dupa_id(conn, id_)
    return asistent._mesaj(r, set()) if r is not None else None


@calculator_bp.route('/api/asistent/calculator/predare', methods=['POST'])
@login_required
@_doar_ion
def post_predare():
    """„Give back": Ion da browserul inapoi. Corp `{motiv: gata|renunt, origine?}`. Opreste unitatea (503 `releu_indisponibil` daca nu se poate; starea
    ramane si se reia) si trece starea pe `oprit`. 200 `{preluare: {stare: oprit}, mesaj}`: la `gata`, mesajul lui Ion (`stare: nou`, text pentru conducator,
    `eveniment {fel: predare, origine, la, parola_neimpartita}`) in aceeasi scriere cu starea; la `renunt`, `mesaj: null` si conducatorul nu e trezit.
    `parola_neimpartita` e adevarat doar cu `PIF_CALCULATOR_RELEU_VERIFICAT=1` (regula 4). Fara preluare in curs: 409 `nu_e_preluare`, in afara unei
    repetari (acelasi motiv, sub 10 minute dupa prima predare: 200 cu aceeasi raspuns si `repetat: true`)."""
    cerere, eroare = _corp(CAMPURI_PREDARE)
    if eroare:
        return eroare
    corp, origine_cerere = cerere
    motiv = corp.get('motiv')
    if not isinstance(motiv, str) or motiv not in MOTIVE:
        return _eroare(400, 'corp_invalid', 'corpul.motiv: una din %s' % '|'.join(MOTIVE))
    try:
        st = _vedere()
        if not _activa(st):
            return _repetare_predare(st, motiv)
        try:
            _unitate('stop')
        except EroareUnitate as e:
            logger.warning('Calculator: unitatea nu s-a oprit la predare: %s', e)
            return _eroare(503, 'releu_indisponibil', 'releul nu se opreste; incearca din nou')
        acum = _acum()
        via = 'sesiune' if 'authenticated' in session else 'dispozitiv'
        with _blocat():
            st = _incarca()
            if not _activa(st):                                  # alta cerere a predat intre timp
                return _repetare_predare(st, motiv)
            origine = origine_cerere or st['origine']
            mesaj_id = None
            if motiv == 'gata':
                eveniment = {'fel': 'predare', 'origine': origine, 'la': _z(acum),
                             'parola_neimpartita': os.environ.get('PIF_CALCULATOR_RELEU_VERIFICAT') == '1'}
                text = 'I logged in on %s. Go on where you stopped.' % _host(origine) if origine else 'I logged in. Go on where you stopped.'
                with asistent._fir_scriere() as fir:
                    ion = {'id': asistent._id_mesaj(fir), 'ts': _z(acum), 'cine': 'ion', 'tip': 'mesaj', 'titlu': None,
                           'text': text, 'sursa': 'scris', 'item_id': None, 'task_id': None, 'link': None,
                           'butoane': [], 'raspuns_la': None, 'stare': 'nou', 'stare_detaliu': None, 'via': via,
                           'ref': None, 'tinta': 'auto', 'alegere': None, 'atasamente': [], 'eveniment': eveniment,
                           'calculator_preluare': st['id']}
                    fir.adauga(ion)
                mesaj_id = ion['id']
            _scrie_preluare(_fara_preluare({'id': st['id'], 'motiv': motiv, 'la': _z(acum), 'mesaj': mesaj_id}))
            _sterge(F_BILET)
        return _raspuns_predare(_mesaj_dupa_id(mesaj_id))
    except asistent._ERORI_STOCARE:
        return _eroare_stocare()


def _repetare_predare(st, motiv):
    """Fara preluare in curs: o predare repetata (retrimisa de client dupa o conexiune cazuta) primeste raspunsul primei; altfel 409."""
    ultima = st['ultima_predare']
    la = _moment(ultima.get('la')) if ultima else None
    if la is not None and ultima.get('motiv') == motiv and 0 <= (_acum() - la).total_seconds() < REPETARE_PREDARE_S:
        return _raspuns_predare(_mesaj_dupa_id(ultima.get('mesaj')), repetat=True)
    return _eroare(409, 'nu_e_preluare', 'nu e nicio preluare in curs')
