import contextlib
import os
import re
import uuid
import functools
from datetime import datetime

try:
    import fcntl
except ImportError:                               # Windows (dezvoltare)
    fcntl = None
    import msvcrt

from flask import session, request, jsonify, redirect, url_for, abort, make_response
from database import get_db


# ============ DATE CALENDARISTICE ============
# Regula: nu stocam niciodata o data pe care nu o putem citi. Formularele scriu
# deja ISO (DatePicker), dar API-ul accepta orice string — asa a ajuns in baza
# `23.02.2026` pe un proiect si `02.07.2026` pe un task, invizibile in Calendar
# fiindca nimic nu le putea plasa pe o zi.

# `data_incepere` a plecat in v36, `data_planificata` in v33 — nu mai exista coloane
# cu numele lor, deci n-au ce cauta aici.
DATE_FIELDS = frozenset({
    'data_start', 'data_sfarsit', 'data_scadenta', 'data_finalizare',
})

_ISO_PREFIX = re.compile(r'^\d{4}-\d{2}-\d{2}')
_ZI_LUNA_AN = re.compile(r'^(\d{1,2})[./-](\d{1,2})[./-](\d{2}|\d{4})$')


def norm_date(value, camp='data'):
    """String ISO ('YYYY-MM-DD', sau un timestamp ISO neatins) pentru o data pe
    care o putem citi. Ridica ValueError pentru orice altceva.

    Gol ramane gol — nu inventam date. Valorile care incep deja cu ISO se intorc
    NEMODIFICATE, ca sa nu ciuntim timestampurile (`data_finalizare`).
    """
    if value is None:
        return value
    if not isinstance(value, str):
        raise ValueError(f'Campul „{camp}” trebuie sa fie text, nu {type(value).__name__}')
    v = value.strip()
    if not v:
        return ''
    if _ISO_PREFIX.match(v):
        # Validam ziua, ca sa nu treaca 2026-02-31.
        try:
            datetime.strptime(v[:10], '%Y-%m-%d')
        except ValueError:
            raise ValueError(f'Campul „{camp}”: data „{v}” nu exista in calendar')
        return v
    m = _ZI_LUNA_AN.match(v)
    if m:
        zi, luna, an = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if an < 100:
            an += 2000
        try:
            return datetime(an, luna, zi).strftime('%Y-%m-%d')
        except ValueError:
            raise ValueError(f'Campul „{camp}”: data „{v}” nu exista in calendar')
    raise ValueError(
        f'Campul „{camp}”: nu inteleg data „{v}”. Foloseste ZZ.LL.AAAA sau AAAA-LL-ZZ.')


def _norm_dates(obj, adancime=0):
    """Normalizeaza pe loc campurile de data dintr-un body JSON, oricat de
    adanc (importul de debrief are proiect + taskuri[] + implementari[])."""
    if adancime > 12:
        return obj
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in DATE_FIELDS:
                obj[k] = norm_date(v, k)
            else:
                _norm_dates(v, adancime + 1)
    elif isinstance(obj, list):
        for item in obj:
            _norm_dates(item, adancime + 1)
    return obj


def get_json_or_400():
    """Parsed JSON body as dict, or abort with a 400 JSON error.

    Palnia unica pentru toate scrierile JSON (28 de endpointuri), deci si locul
    potrivit pentru normalizarea datelor: o data aici, nu la fiecare INSERT.
    """
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(make_response(jsonify({'error': 'Body JSON invalid sau lipsa'}), 400))
    try:
        _norm_dates(data)
    except ValueError as e:
        abort(make_response(jsonify({'error': str(e)}), 400))
    return data


# ============ CE TRIMITE UN PROIECT INCHIS ============
# Conditia pe care o pun, cuvant cu cuvant, cele trei rute care raspund la „ce am
# de facut": boardul „Astăzi", pickerul lui si panoul zilei din Calendar. Aceeasi
# intrebare nu poate avea doua raspunsuri pe trei rute — de-asta sta intr-un loc.
#
# Un proiect deschis trimite tot. Unul INCHIS trimite doar ce ai adaugat in el
# DUPA inchidere: urmarea lucrarii (PV-ul de trimis, factura de primit), nu
# resturile ramase deschise din timpul ei. Ion, 2026-09-28: „trebuie sa apara in
# astazi taskul ce il adaug si in fisa proiect; celelalte vechi nu trebuiesc
# atinse din moment ce este inchis proiectul." Pana atunci nu trimitea NIMIC
# (2026-08-21), deci un task adaugat de pe Acasa pentru azi pe un proiect
# finalizat se crea si nu aparea decat in pagina proiectului.
#
# `>=` si nu `>`: ziua inchiderii e chiar ziua in care scrii „de trimis PV".
# A doua conditie tine neatinse taskurile de dinainte de regula. Pe 2026-09-28
# statea exact unul care ar fi trecut de prima: „De trimis PV" (Înlocuire fibră
# optică, inchis pe 19.08, taskul adaugat pe 21.08, termen 21.08) — ar fi
# reaparut pe Acasa ca restanta de cinci saptamani, si Ion a cerut ca cele vechi
# sa ramana cum sunt. Aliasuri presupuse: `t` (tasks), `p` (proiecte).
TASK_PROIECT_VIU = """(p.status != 'finalizat' OR (
        date(t.created_at) >= date(p.data_finalizare)
        AND date(t.created_at) >= date('2026-09-28')))"""


VALID_TABLES = {
    'proiecte', 'tasks', 'task_subtasks',
    'global_tasks', 'implementari', 'app_settings', 'sabloane', 'stari_proiect', 'liste', 'sabloane_stiri',
    'stiri_articole', 'stiri_evidentieri', 'stiri_citite', 'marcaje',
}

UPLOAD_IMPLICIT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'uploads')


def cale_uploads(env=None):
    """Directorul fisierelor urcate (APK-uri, build-ul Torqa web, anexe): `PIF_UPLOAD_FOLDER`,
    altfel `uploads/` de langa cod, ca inainte de variabila. O valoare goala sau doar spatii
    cade pe implicit; una relativa se rezolva fata de directorul de lucru al procesului."""
    brut = (os.environ if env is None else env).get('PIF_UPLOAD_FOLDER', '').strip()
    return os.path.abspath(brut) if brut else UPLOAD_IMPLICIT


UPLOAD_FOLDER = cale_uploads()
os.makedirs(UPLOAD_FOLDER, exist_ok=True)


@contextlib.contextmanager
def blocare_fisier(cale):
    """O singura executie a blocului la un moment dat, intre firele si workerii gunicorn: blocare pe fisierul `cale`
    (creat la nevoie, ramane gol pe disc). `flock` tine de descriptor, deci doua fire ale aceluiasi proces, fiecare cu
    `open`-ul lui, se asteapta la fel ca doua procese."""
    with open(cale, 'a+b') as fh:
        if fcntl is not None:
            fcntl.flock(fh, fcntl.LOCK_EX)
        else:                                     # pragma: no cover - doar Windows
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1)
        try:
            yield
        finally:
            if fcntl is not None:
                fcntl.flock(fh, fcntl.LOCK_UN)
            else:                                 # pragma: no cover
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)


def safe_table(table_name):
    if table_name not in VALID_TABLES:
        raise ValueError(f"Invalid table name: {table_name}")
    return table_name


def generate_uuid():
    return str(uuid.uuid4())


def id_ocupat(cursor, tabela, item_id):
    """Torqa creeaza cu id-ul facut pe dispozitiv (taskuri, proiecte, perioade), ca o cerere repetata dupa un raspuns
    pierdut sa nu dubleze nimic. Id-ul existent primeste 409 cu id-ul in corp, nu 500 din
    cheia primara: clientul afla ca e deja acolo si trece la PUT."""
    cursor.execute(f'SELECT 1 FROM {tabela} WHERE id = ?', (item_id,))
    if cursor.fetchone() is None:
        return None
    return jsonify({'error': 'Exista deja', 'id': item_id}), 409


def safe_next_url(value, default='/'):
    """Unde te intorci dupa login: `value` daca e o cale a ACESTUI site, altfel `default`.

    Accepta doar o cale relativa care incepe cu UN singur `/`. Restul ar putea duce
    browserul pe alt site dupa ce ai tastat PIN-ul: `//host` (relativ la protocol),
    `/\\host` (browserul citeste `\\` ca `/`), `https://...` sau `javascript:...` (nu
    incep cu `/`), si orice caracter de control sau spatiu — browserul scoate tab-ul si
    newline-ul din URL, deci `/<tab>/host` devine `//host`. Caracterele permise sunt doar
    ASCII tiparibil: un URL corect are restul percent-codat. Aceeasi regula e oglindita in
    `destinatie()` din templates/login.html (un test le tine la fel).
    """
    if not isinstance(value, str) or not value or len(value) > 2048:
        return default
    if value[0] != '/' or value.startswith('//'):
        return default
    for ch in value:
        if ch == '\\' or not ('!' <= ch <= '~'):
            return default
    return value


# Rutele pe care tokenul de dispozitiv (PIF_DEVICE_TOKEN, folosit de Torqa pe telefon si
# pe desktop) NU le deschide, cu orice metoda: ele restaureaza, exporta sau inlocuiesc
# baza, codul de pe server, APK-ul (oricare canal: `/api/app/upload` ii acopera pe
# amandoi), build-ul web al Torqa (`/api/torqa/web/`, ca prefix: orice ruta de
# administrare adaugata acolo nu trebuie sa pice pe deschis), cheia vault-ului ori calendarul
# Outlook (`/api/outlook/`: snapshot-ul il scrie scriptul de pe PC-ul de job, nu un telefon), sursele
# paginii System maintenance (`/api/sistem/sursa/`: le scriu masinile) si coada de decizii
# (`/api/sistem/decizii`, ca prefix: GET-ul, `/<uid>/preluat` si `/<uid>/consumat`; dispozitivul nu
# citeste comenzile si nu le marcheaza preluate sau consumate) si loturile de mail (`/api/mail/`: exportul Outlook
# al PC-ului, cu corpul mailurilor, pe care il judeca Mail Tasks pe server) si Gantt-ul echipei (`/api/echipa/sursa`: tine secretul planului; `/api/echipa/sincronizeaza`: jobul zilnic al
# serverului; `GET /api/echipa` si `POST /api/echipa/trimite` raman deschise dispozitivului). Prefixul `/api/sistem/decizii` nu
# prinde singularul `/api/sistem/decizie` (butonul din Torqa) si nici `/api/sistem/decizie/<uid>/anulare`
# (Ion anuleaza din telefon), nici `/api/sistem/amanare`, nici `/api/sistem` (vederea combinata):
# toate raman deschise dispozitivului. Un dispozitiv pierdut nu trebuie sa poata mai mult decat sa
# citeasca si sa editeze proiecte si taskuri. Ele raman pe PIF_API_TOKEN.
DEVICE_TOKEN_DENIED = (
    '/api/restore', '/api/backup', '/api/admin/', '/admin/',
    '/api/app/upload', '/api/torqa/web/', '/api/obsidian/vault-key', '/api/obsidian/vault-sync',
    '/api/outlook/', '/api/sistem/sursa/', '/api/sistem/decizii', '/api/mail/', '/api/echipa/sursa',
    '/api/echipa/sincronizeaza', '/api/torqa/erori/',
)

# Rutele pe care dispozitivul doar CITESTE. Notele din vault (`/api/vault/note`) stau sub DEVICE_TOKEN_READ_ONLY_PREFIX, mai jos;
# `/api/obsidian/note` a plecat pe 2026-12-06 (alias al lui `/api/vault/note`, iar Obsidian e retras). Ce nota se da dispozitivului
# hotaraste lista de excluderi din vault (`references/vault-exclude.txt`, `_exclus` in `blueprints/obsidian.py`), nu lista asta.
# `/api/materiale`: Torqa citeste centralizatorul; snapshot-ul il scrie doar colectorul de pe
# PC-ul de job (blueprints/materiale.py); la fel incercarea esuata (`PUT /api/materiale/incercare`).
DEVICE_TOKEN_READ_ONLY = ('/api/materiale', '/api/materiale/incercare')
# La fel, pentru rute cu parametru in cale (potrivirea exacta de mai sus nu le prinde): cititorul de vault din Torqa
# (`blueprints/vault.py`: `/api/vault/tree|note|search|term|link`, `/vault-file/<cale>`). Prefixul `/vault-file/` nu prinde
# `/vault-file` si nici `/pdfjs/` (viewerul, cod static); orice metoda alta decat GET/HEAD/OPTIONS e refuzata dispozitivului.
DEVICE_TOKEN_READ_ONLY_PREFIX = ('/api/vault/', '/vault-file/')
_METODE_DE_CITIRE = frozenset(('GET', 'HEAD', 'OPTIONS'))
# Exceptia de la regula de mai sus (potrivire exacta): lista „Recent” a cititorului (`PUT /api/vault/recent`, blueprints/vault.py) o scrie
# Torqa de pe telefon, deci dispozitivul trebuie sa poata scrie acolo. Corpul e validat si marginit (20 de intrari, cai normalizate,
# o singura cheie din `app_settings`); orice alta scriere sub `/api/vault/` ramane refuzata. `DEVICE_TOKEN_DENIED` bate si exceptia.
# A doua: `POST /api/vault/nota-teren` (nota de teren din Torqa) doar ADAUGA o linie in `notes.md` al unui proiect, sub antetul zilei
# (calea, textul si limita de 60/ora sunt verificate in `blueprints/vault.py`); un telefon pierdut tot nu rescrie note (`PUT /api/vault/note` ramane 401).
# Cheia e calea (potrivire exacta), valoarea e singura metoda de scriere permisa pe ea.
DEVICE_TOKEN_WRITE_EXCEPTIONS = {'/api/vault/recent': 'PUT', '/api/vault/nota-teren': 'POST'}

# Invers: rutele pe care dispozitivul doar SCRIE (POST). `/api/torqa/erori`: Torqa raporteaza erorile ei, dar nu citeste lista
# (o citesc jobul din Knowledge si brief-ul, cu tokenul de masina); `/api/torqa/erori/<fp>/stare` e in DEVICE_TOKEN_DENIED.
DEVICE_TOKEN_WRITE_ONLY = ('/api/torqa/erori',)


def device_token_denied(method, path):
    """True daca tokenul de dispozitiv nu are voie sa faca `method` pe `path`.

    O singura regula pentru toata lista, in functie de metoda: ce se refuza cu totul sta in
    DEVICE_TOKEN_DENIED, ce se poate doar citi in DEVICE_TOKEN_READ_ONLY (potrivire exacta) si
    DEVICE_TOKEN_READ_ONLY_PREFIX (prefix, pentru rute cu parametri), ce se poate doar scrie in
    DEVICE_TOKEN_WRITE_ONLY."""
    if path.startswith(DEVICE_TOKEN_DENIED):
        return True
    if path in DEVICE_TOKEN_WRITE_EXCEPTIONS:
        return method not in _METODE_DE_CITIRE and method != DEVICE_TOKEN_WRITE_EXCEPTIONS[path]
    if path in DEVICE_TOKEN_WRITE_ONLY and method != 'POST':
        return True
    if path in DEVICE_TOKEN_READ_ONLY or path.startswith(DEVICE_TOKEN_READ_ONLY_PREFIX):
        return method not in _METODE_DE_CITIRE
    return False


# Campurile pe care tokenul de dispozitiv nu le scrie, pe nicio ruta. `vault_folder` hotaraste
# in ce README scrie serverul statusul proiectului (cu commit + push in Knowledge) si ce note
# listeaza butonul Wiki; pana pe 2026-12-05 hotara si ce note citea dispozitivul (`PUT {vault_folder:
# "wiki/personal"}` urmat de un GET deschidea orice folder). Citirea nu mai depinde de el (lista de
# excluderi din vault), dar scrierea in README ramane a masinilor. Torqa nu-l trimite niciodata; il
# seteaza `pif-sync.py link`, cu PIF_API_TOKEN.
DEVICE_TOKEN_DENIED_FIELDS = ('vault_folder',)


def refuse_device_token_fields(*bodies):
    """Opreste cu 403 scrierea facuta cu tokenul de dispozitiv care atinge un camp din
    DEVICE_TOKEN_DENIED_FIELDS, in oricare dintre corpurile date (un debrief tine proiectul
    intr-un sub-obiect). Sesiunea cu PIN si tokenul de masina trec neatinse."""
    from flask import g
    if getattr(g, 'api_token_scope', None) != 'device':
        return
    for body in bodies:
        if not isinstance(body, dict):
            continue
        for camp in DEVICE_TOKEN_DENIED_FIELDS:
            if camp in body:
                abort(make_response(jsonify(
                    {'error': f'{camp} nu se scrie cu tokenul de dispozitiv'}), 403))


def scope_token_cerere():
    """Ce fel de Bearer valid poarta cererea: `'full'` (PIF_API_TOKEN, masinile), `'device'`
    (PIF_DEVICE_TOKEN, Torqa; refuzat unde zice `device_token_denied`) sau None. Pura: nu atinge `g`,
    deci o poate chema si limita de cereri, inainte sa se stie ce ruta urmeaza."""
    import hmac as _hmac
    auth = request.headers.get('Authorization', '')
    if not (auth.startswith('Bearer ') and len(auth) > 7):
        return None
    provided = auth[7:].strip()
    for scope, env in (('full', 'PIF_API_TOKEN'), ('device', 'PIF_DEVICE_TOKEN')):
        token = os.environ.get(env, '').strip()
        # Pe octeti: compare_digest pe `str` cu un caracter non-ASCII (antet murdar) arunca TypeError, deci 500.
        if token and _hmac.compare_digest(token.encode('utf-8'), provided.encode('utf-8')):
            if scope == 'device' and device_token_denied(request.method, request.path):
                return None
            return scope
    return None


def _check_api_token():
    """Valideaza Bearer-ul din Authorization: PIF_API_TOKEN (masini: Cowork, scripturi,
    deploy) sau PIF_DEVICE_TOKEN (Torqa), cel din urma refuzat unde zice
    `device_token_denied`. Intoarce True daca tokenul e valid aici. Pune
    g.api_token_auth = True, ca CSRF sa sara verificarea pentru cererile
    masina-la-masina, si g.api_token_scope."""
    from flask import g
    scope = scope_token_cerere()
    if scope is None:
        return False
    g.api_token_auth = True
    g.api_token_scope = scope
    return True


def login_required(f):
    @functools.wraps(f)
    def decorated_function(*args, **kwargs):
        if 'authenticated' in session:
            return f(*args, **kwargs)
        # Machine-to-machine: Accept Bearer token from Cowork / external tools
        if _check_api_token():
            return f(*args, **kwargs)
        if request.path.startswith('/api/'):
            return jsonify({'error': 'Unauthorized'}), 401
        return redirect(url_for('login_page'))
    return decorated_function


def get_app_setting(key, default=None):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT value FROM app_settings WHERE key = ?', (key,))
    row = cursor.fetchone()
    conn.close()
    return row['value'] if row else default


def set_app_setting(key, value):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        'INSERT INTO app_settings (key, value, updated_at) VALUES (?, ?, ?) '
        'ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at',
        (key, value, datetime.now().isoformat())
    )
    conn.commit()
    conn.close()
