# Obsidian vault <-> server
# Vault-ul lui Ion (repo-ul git Knowledge) are o oglinda pe server, o clona in
# `~/Projects/Knowledge`; calea ei sta in `app_settings` (`obsidian_vault_path`) si o pune
# `vault-sync` la prima clonare. Din ea serverul:
#   - listeaza notele unui proiect (`proiecte.vault_folder`) si le citeste, pentru butonul Wiki din Torqa;
#   - le citeste pe toate pentru cititorul de vault din Torqa (`blueprints/vault.py`): tokenul de dispozitiv
#     vede tot ce nu e pe lista de excluderi (`_exclus`, mai jos), sesiunea si tokenul de masina vad tot;
#   - scrie inapoi frontmatter-ul README-ului unui proiect (statusul), cu commit + push;
#   - NU mai rescrie note: `PUT /api/obsidian/note` a plecat pe 2026-10-03, iar `GET /api/obsidian/note` (alias al lui `/api/vault/note`) pe 2026-12-06.
# Oglinda se reimprospateaza din git (fetch + reset --hard), deci repo-ul ramane sursa adevarului.

import logging
import os
import posixpath
import re
import subprocess
import threading
import time
import unicodedata
from datetime import datetime, timedelta, timezone

from flask import Blueprint, g, jsonify, request

from database import get_db
from utils import get_app_setting, set_app_setting, login_required

obsidian_bp = Blueprint('obsidian', __name__)
logger = logging.getLogger('pif_dashboard')

# ---------------------------------------------------------------------------
# Constants & cache
# ---------------------------------------------------------------------------

OBSIDIAN_SETTING_KEY = 'obsidian_vault_path'
_obsidian_cache = {'path': None, 'sig': None, 'notes': None}
_OBSIDIAN_SKIP_DIRS = {'.obsidian', '.trash', '.git', '.smart-env', 'node_modules'}

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _obsidian_vault():
    """Return the configured vault path, or None if unset/missing."""
    path = (get_app_setting(OBSIDIAN_SETTING_KEY) or '').strip()
    if not path or not os.path.isdir(path):
        return None
    return path


def _obsidian_safe_path(vault, rel):
    """Resolve a vault-relative path safely (defends against path traversal).
    Returns an absolute path only if it stays inside the vault AND is a .md file."""
    if not vault or not rel:
        return None
    rel = str(rel).replace('\\', '/')
    fara_slash = rel.lstrip('/')
    # Un `/` in fata se ignora la o cale din vault (`/wiki/a.md`), dar o cale al carei prim
    # segment exista in radacina sistemului (`/tmp/...`) e absoluta si se rezolva ca atare: pe
    # POSIX `lstrip` ar fi mutat-o in `vault/tmp/...`, o nota pe care apelantul n-o ceruse.
    if rel.startswith('/') and os.path.lexists('/' + fara_slash.split('/')[0]):
        candidate = os.path.realpath(rel)
    else:
        candidate = os.path.realpath(os.path.join(vault, fara_slash))
    vault_real = os.path.realpath(vault)
    inside = candidate == vault_real or candidate.startswith(vault_real + os.sep)
    if not inside or not candidate.lower().endswith('.md'):
        return None
    return candidate


def _obsidian_walk(vault):
    """Walk the vault, yielding (relpath, abspath, mtime, size) for every .md
    file, skipping Obsidian/system folders.

    Filtrul pe foldere de top (setarea `obsidian_folders`) a fost scos in v28:
    servea doar pagina Notite si cautarea in vault, amandoua disparute. Notele
    de proiect se citesc tintit prin `proiecte.vault_folder`, nu prin indexul
    global — asta ramane doar ca indicator „vault valid, N notite"."""
    vault_real = os.path.realpath(vault)
    out = []
    for root, dirs, files in os.walk(vault_real):
        dirs[:] = [d for d in dirs if d not in _OBSIDIAN_SKIP_DIRS and not d.startswith('.')]
        for fname in files:
            if not fname.lower().endswith('.md'):
                continue
            abspath = os.path.join(root, fname)
            try:
                st = os.stat(abspath)
            except OSError:
                continue
            rel = os.path.relpath(abspath, vault_real).replace('\\', '/')
            out.append((rel, abspath, st.st_mtime, st.st_size))
    return out


def _obsidian_index(vault):
    """Cached list of note dicts {path, title, folder, mtime, size}.

    Din v28 singurul consumator e numaratoarea din config (indicator de vault
    valid), deci nu mai citim continutul fisierelor — doar le enumeram."""
    files = _obsidian_walk(vault)
    sig = tuple(sorted((rel, mtime) for rel, _a, mtime, _s in files))
    if (_obsidian_cache['path'] == vault and _obsidian_cache['sig'] == sig
            and _obsidian_cache['notes'] is not None):
        return _obsidian_cache['notes']

    notes = [{
        'path': rel, 'title': os.path.basename(rel)[:-3],
        'folder': os.path.dirname(rel), 'mtime': mtime, 'size': size,
    } for rel, _abspath, mtime, size in files]
    notes.sort(key=lambda n: n['path'].lower())
    _obsidian_cache.update({'path': vault, 'sig': sig, 'notes': notes})
    return notes


def _obsidian_config_dict():
    """Current Obsidian config as a JSON-serialisable dict."""
    raw = (get_app_setting(OBSIDIAN_SETTING_KEY) or '').strip()
    vault = _obsidian_vault()
    return {
        'configured': bool(raw),
        'vault_path': raw,
        'valid': vault is not None,
        'note_count': len(_obsidian_index(vault)) if vault else 0,
    }


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

# Cele doua rute `/api/obsidian/config` (GET/PUT calea vaultului) au plecat pe
# 2026-08-15: erau ale unei pagini de administrare scoase din navigatie in iulie.
# Nimic nu le mai chema. Calea nu se mai seteaza dintr-o pagina: o pune `vault-sync` la
# prima clonare (in `~/Projects/Knowledge`) sau se scrie direct in `app_settings`.
#
# `_obsidian_config_dict()` si `OBSIDIAN_SETTING_KEY` RAMAN — le foloseste
# `vault-sync`, care e viu.


# ---------------------------------------------------------------------------
# Lista de excluderi pentru tokenul de dispozitiv
# ---------------------------------------------------------------------------
#
# Tokenul de dispozitiv (Torqa pe telefon si pe desktop) citeste tot vault-ul MAI PUTIN ce e pe lista de
# excluderi; sesiunea cu PIN si tokenul de masina citesc tot, ca inainte. Pana pe 2026-12-05 dispozitivul
# citea doar notele din `vault_folder` de proiect (nota `wiki/job/pif-dashboard.md` tinea atunci tokenul de masina
# si PIN-ul; din 2026-10-03 nu mai tine secrete, iar scanerul vault-ului gaseste 0 secrete in arborele curent).
#
# Lista sta in vault, la `references/vault-exclude.txt` (o scrie Ion; serverul o ia odata cu oglinda), ca
# depozitul public sa nu publice numele cailor sensibile. Format: o cale relativa la radacina vault-ului pe rand;
# `/` la final = folder; `#` = comentariu doar la inceputul randului; randurile goale se ignora; BOM-ul se ignora. O cale fara `/`
# la final exclude fisierul cu numele ala SI tot ce e sub el (daca e folder, uitarea slash-ului nu deschide nimic).
# Fara globuri (`*`, `?`, `[`: se exclude folderul literal de dinaintea lor, cu avertisment in log). Comparatia ignora majusculele si forma Unicode.
#
# Minimul din cod se aplica MEREU, si cu lista prezenta: `tools/`, `.claude/`, `.git/`, lista insasi si orice fisier sau
# folder ascuns (nume care incepe cu `.`). Lista doar adauga; un fisier gol sau trunchiat nu deschide nimic in plus.
# Lipsa fisierului = doar minimul. Un fisier care EXISTA dar nu se poate citi = totul exclus (esec inchis).
# La un `git reset --hard` fisierul lipseste o clipa: cat timp l-am citit in ultimele 60 s, se tine lista veche.

EXCLUDE_FILE = 'references/vault-exclude.txt'
FAMILII_FILE = 'references/data/familii.json'                    # numele afisate ale familiilor; il citeste serverul (blueprints/vault.py), nu telefonul
_EXCLUDE_MINIM = ('tools', '.claude', '.git', EXCLUDE_FILE, FAMILII_FILE)      # lista isi numeste caile sensibile: nici ea nu se citeste de pe telefon
_EXCLUDE_MAX_BYTES = 256 * 1024
_EXCLUDE_GRATIE_S = 60
_exclude_cache = {'vault': None, 'sig': None, 'reguli': (), 'vazut': 0.0}
_exclude_lock = threading.Lock()


def _forma(text):
    return unicodedata.normalize('NFC', text).casefold()


def _parseaza_reguli(text):
    """Regulile din textul fisierului, normalizate (fara `/` la capete, fara `./`, forma comparatiei).

    `#` e comentariu DOAR la inceputul randului (dupa strip): un `#` in mijloc face parte din nume (`raw/clienti/Plan #3/`); taiat la `#`
    ar fi dat regula `raw/clienti/plan`, adica o excludere care nu exclude ce voia Ion. O regula cu `*`, `?` sau `[` nu e glob (nu exista
    globuri): ca sa nu esueze deschis, se exclude folderul literal de dinaintea primului caracter special (`raw/clienti/*` ->
    `raw/clienti`; una fara folder literal, `*.pdf`, se ignora) si se scrie un avertisment."""
    reguli = []
    for linie in text.splitlines():
        linie = linie.strip().replace('\\', '/')
        if not linie or linie.startswith('#'):
            continue
        while linie.startswith('./'):
            linie = linie[2:]
        parti = [p for p in linie.split('/') if p]
        if not parti or any(p in ('.', '..') for p in parti):
            continue
        if any(c in linie for c in '*?['):
            literale = []
            for p in parti:
                if any(c in p for c in '*?['):
                    break
                literale.append(p)
            logger.warning('vault: %s: regula %r are caractere de glob (nu se suporta); %s', EXCLUDE_FILE, linie,
                           'se exclude %r' % '/'.join(literale) if literale else 'se ignora')
            parti = literale
            if not parti:
                continue
        reguli.append(_forma('/'.join(parti)))
    return tuple(reguli)


def _reguli_excludere(vault):
    """(reguli din fisier) sau None daca fisierul exista si nu se poate citi (atunci totul e exclus)."""
    cale = os.path.join(vault, *EXCLUDE_FILE.split('/'))
    acum = time.monotonic()
    with _exclude_lock:
        c = _exclude_cache
        try:
            real = os.path.realpath(cale)
            radacina = os.path.realpath(vault)
            if real != radacina and not real.startswith(radacina + os.sep):
                raise FileNotFoundError(cale)          # o legatura care scoate lista din oglinda nu e lista
            st = os.stat(real)
            sig = (st.st_mtime_ns, st.st_size)
            if c['vault'] == vault and c['sig'] == sig:
                c['vazut'] = acum
                return c['reguli']
            if st.st_size > _EXCLUDE_MAX_BYTES:
                raise OSError('prea mare')
            with open(real, 'r', encoding='utf-8-sig', errors='replace') as fh:
                reguli = _parseaza_reguli(fh.read())
            c.update({'vault': vault, 'sig': sig, 'reguli': reguli, 'vazut': acum})
            return reguli
        except FileNotFoundError:
            if c['vault'] == vault and c['sig'] is not None and acum - c['vazut'] < _EXCLUDE_GRATIE_S:
                return c['reguli']
            c.update({'vault': vault, 'sig': None, 'reguli': (), 'vazut': 0.0})
            return ()
        except OSError:
            logger.warning('vault: %s exista dar nu se poate citi; dispozitivul nu citeste nimic', EXCLUDE_FILE)
            return None


def _filtru_exclus(vault):
    """Functia `exclus(rel) -> bool` pe regulile de acum (fisierul se citeste o data, nu la fiecare cale)."""
    reguli = _reguli_excludere(vault)

    def exclus(rel):
        if reguli is None:
            return True
        parti = [p for p in str(rel).replace('\\', '/').split('/') if p]
        if not parti or any(p.startswith('.') for p in parti):
            return True
        forma = _forma('/'.join(parti))
        for r in _EXCLUDE_MINIM + reguli:
            if forma == r or forma.startswith(r + '/'):
                return True
        return False
    exclus.reguli = reguli                  # cheia pentru cache-urile care tin o lista deja filtrata (None = totul exclus)
    return exclus


def _exclus(rel, vault=None):
    """True daca `rel` (cale reala, relativa la radacina oglinzii; sub `raw/` e `raw/...`) nu se da dispozitivului.

    Se aplica pe CALEA REALA si INAINTE de `isfile`, ca 403 si 404 sa nu arate ce fisiere exista. Sesiunea si tokenul de
    masina nu trec pe aici (`_este_dispozitiv`)."""
    vault = vault or _obsidian_vault()
    if not vault:
        return True
    return _filtru_exclus(vault)(rel)


def _este_dispozitiv():
    """True cand cererea e facuta cu tokenul de dispozitiv si fara sesiune (sesiunea castiga, ca la `login_required`)."""
    from flask import session
    return 'authenticated' not in session and getattr(g, 'api_token_scope', None) == 'device'


def _rel_oglinda(vault, real):
    """Calea RELATIVA la oglinda a unei cai reale, sau None daca iese din oglinda. `raw/` e o legatura spre folderul Insync
    (realpath iese din radacina), deci o cale reala din `realpath(oglinda/raw)` se scrie `raw/<restul>`."""
    radacina = os.path.realpath(vault)
    if real == radacina or real.startswith(radacina + os.sep):
        return os.path.relpath(real, radacina).replace(os.sep, '/')
    raw = os.path.realpath(os.path.join(radacina, 'raw'))
    if os.path.isdir(raw) and real.startswith(raw + os.sep):
        return 'raw/' + os.path.relpath(real, raw).replace(os.sep, '/')
    return None


def _nota_raspuns(vault, rel):
    """Raspunsul `GET /api/vault/note` (in `blueprints/vault.py`): {path, title, content, mtime}.

    Dispozitivul citeste doar ce nu e exclus. Verificarea vine INAINTE de `isfile`, ca 403 vs 404 sa nu arate dispozitivului ce
    fisiere exista; se cearca atat calea ceruta (normalizata), cat si calea reala (o legatura simbolica nu scoate o nota din lista)."""
    if any(ord(c) < 32 for c in str(rel)):                      # un NUL ar da ValueError in realpath (500 cu traceback)
        return jsonify({'error': 'Cale invalida', 'code': 'cale_invalida'}), 400
    abspath = _obsidian_safe_path(vault, rel)
    if not abspath:
        return jsonify({'error': 'Nota nu a fost găsită', 'code': 'nu_exista'}), 404
    if _este_dispozitiv():
        exclus = _filtru_exclus(vault)
        cerut = posixpath.normpath(str(rel).replace('\\', '/').lstrip('/'))
        if exclus(cerut) or exclus(_rel_oglinda(vault, abspath) or ''):
            return jsonify({'error': 'Nota nu se da tokenului de dispozitiv', 'code': 'exclus'}), 403
    if not os.path.isfile(abspath):
        return jsonify({'error': 'Nota nu a fost găsită', 'code': 'nu_exista'}), 404
    try:
        with open(abspath, 'r', encoding='utf-8', errors='ignore') as fh:
            content = fh.read()
        mtime = os.path.getmtime(abspath)
    except OSError as e:
        logger.warning('vault: citirea unei note a esuat: %s', e.__class__.__name__)
        return jsonify({'error': 'Eroare la citire', 'code': 'citire'}), 500
    rel_norm = str(rel).replace('\\', '/').lstrip('/')
    return jsonify({
        'path': rel_norm,
        'title': os.path.basename(rel_norm)[:-3],
        'content': content,
        'mtime': mtime,
    })


# ---------------------------------------------------------------------------
# Vault repo sync (clone/pull the Knowledge git repo on this server)
# ---------------------------------------------------------------------------

DEFAULT_VAULT_REPO_HTTPS = 'https://github.com/Urs1470/knowledge.git'
DEFAULT_VAULT_REPO_SSH = 'git@github.com:Urs1470/knowledge.git'
DEFAULT_VAULT_DEST = os.path.expanduser('~/Projects/Knowledge')
DEFAULT_VAULT_BRANCH = 'main'
VAULT_DEPLOY_KEY = os.path.expanduser('~/.ssh/vault_deploy_key')
VAULT_REFRESH_SECONDS = 600  # mirror-ul se împrospătează la accesare, max o dată la 10 min
_vault_refresh_lock = threading.Lock()
_vault_refreshing = False


def _scrub_secrets(text):
    """Strip embedded https credentials (user:token@) from git output."""
    return re.sub(r'https://[^@/\s]+@', 'https://', text or '')


def _git_env():
    """Use the vault deploy key for ssh remotes, if it exists."""
    env = dict(os.environ)
    if os.path.isfile(VAULT_DEPLOY_KEY):
        env['GIT_SSH_COMMAND'] = (
            f'ssh -i {VAULT_DEPLOY_KEY} -o IdentitiesOnly=yes '
            f'-o StrictHostKeyChecking=accept-new'
        )
    return env


def _git(args, cwd=None, timeout=90):
    r = subprocess.run(['git'] + args, cwd=cwd, capture_output=True, text=True,
                       timeout=timeout, env=_git_env())
    return r.returncode, _scrub_secrets(r.stdout.strip()), _scrub_secrets(r.stderr.strip())


# Oglinda se aduce cu istoric de VAULT_HISTORY_DAYS zile (nu `--depth 1`): „nou in vault” (`blueprints/vault.py`, `_schimbari`) cere sa
# vada in `git log` ce s-a adaugat si modificat in ultimele 30 de zile; 45 = cele 30 + o marja pentru comitul de la granita, care iese
# fara parinte. Costul la 2026-12-07: ~2.000 de comituri in 45 de zile.
VAULT_HISTORY_DAYS = 45
# Dupa un esec al fetch-ului cu istoric (cod != 0, timeout de 90 s al lui `_git`, OSError) nu se mai incearca VAULT_HISTORY_RETRY_S secunde in
# procesul asta: ruta `vault-sync` e sincrona si n-are voie sa piarda 90 s la fiecare apel cand GitHub e lent. Un succes sterge amanarea.
VAULT_HISTORY_RETRY_S = 6 * 3600
_istoric_amanat_pana = 0.0          # time.monotonic() pana la care se sare direct la `--depth 1`


def _fetch_vault(branch, cwd):
    """`git fetch` al oglinzii cu istoric de VAULT_HISTORY_DAYS zile (`--shallow-since`, data calculata acum, UTC). Daca pica (un vault fara
    comituri in fereastra: „no commits selected for shallow requests”; un git vechi fara optiune; reteaua; timeout; OSError), cade pe
    `--depth 1`, ca inainte, ca oglinda sa ramana la zi, si amana urmatoarea incercare cu istoric cu VAULT_HISTORY_RETRY_S. O oglinda cu
    adancimea 1 se adanceste singura la primul fetch: `--shallow-since` extinde si istoricul unui depozit superficial. Intoarce (cod, stdout,
    stderr) al ultimei incercari, ca `_git`; incercarea de rezerva se comporta ca inainte (un timeout al ei ajunge la apelant)."""
    global _istoric_amanat_pana
    if time.monotonic() >= _istoric_amanat_pana:
        de_la = (datetime.now(timezone.utc) - timedelta(days=VAULT_HISTORY_DAYS)).strftime('%Y-%m-%d')
        try:
            rez = _git(['fetch', '--shallow-since=' + de_la, '--', 'origin', branch], cwd=cwd)
            motiv = None if rez[0] == 0 else (rez[2] or rez[1])[-160:]
        except (subprocess.TimeoutExpired, OSError) as e:
            rez, motiv = None, e.__class__.__name__
        if motiv is None:
            _istoric_amanat_pana = 0.0
            return rez
        _istoric_amanat_pana = time.monotonic() + VAULT_HISTORY_RETRY_S
        logger.warning('vault: fetch --shallow-since=%s a esuat (%s); incerc --depth 1, istoricul se reincearca peste %d h',
                       de_la, motiv, VAULT_HISTORY_RETRY_S // 3600)
    return _git(['fetch', '--depth', '1', '--', 'origin', branch], cwd=cwd)


def _default_vault_repo():
    """SSH cu deploy key dacă există, altfel https (merge doar pe repo public)."""
    return DEFAULT_VAULT_REPO_SSH if os.path.isfile(VAULT_DEPLOY_KEY) else DEFAULT_VAULT_REPO_HTTPS


def _maybe_refresh_vault(vault):
    """Fire-and-forget: if the vault is a git clone and its last fetch is older
    than VAULT_REFRESH_SECONDS, refresh it in a background thread (fetch +
    reset --hard). Callers keep serving the current copy — the next request
    sees the fresh one. No cron needed."""
    global _vault_refreshing
    if not vault:
        return
    git_dir = os.path.join(vault, '.git')
    if not os.path.isdir(git_dir):
        return
    marker = os.path.join(git_dir, 'FETCH_HEAD')
    try:
        last = os.path.getmtime(marker) if os.path.isfile(marker) else 0
    except OSError:
        last = 0
    if time.time() - last < VAULT_REFRESH_SECONDS:
        return
    with _vault_refresh_lock:
        if _vault_refreshing:
            return
        _vault_refreshing = True

    def _refresh():
        global _vault_refreshing
        try:
            rc, _o, _e = _fetch_vault(DEFAULT_VAULT_BRANCH, vault)
            if rc == 0:
                _git(['reset', '--hard', f'origin/{DEFAULT_VAULT_BRANCH}'], cwd=vault)
                _obsidian_cache.update({'path': None, 'sig': None, 'notes': None})
        except Exception:
            pass
        finally:
            _vault_refreshing = False

    threading.Thread(target=_refresh, daemon=True).start()


def _dashboard_git_credentials():
    """If this repo's own origin URL embeds https credentials (how the deploy
    webhook authenticates), reuse them for the vault repo. Returns 'user:token'
    or None. The value never leaves the server (_scrub_secrets on all output)."""
    repo_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        r = subprocess.run(['git', 'config', 'remote.origin.url'], cwd=repo_dir,
                           capture_output=True, text=True, timeout=10)
        m = re.match(r'https://([^@/]+)@', r.stdout.strip())
        return m.group(1) if m else None
    except Exception:
        return None


@obsidian_bp.route('/api/obsidian/vault-key', methods=['POST'])
@login_required
def obsidian_vault_key():
    """Generate (once) an ed25519 deploy key for the vault repo and return the
    PUBLIC half. Register it on GitHub: repo Knowledge -> Settings -> Deploy
    keys -> Add (read-only). The private key never leaves the server."""
    pub_path = VAULT_DEPLOY_KEY + '.pub'
    if not os.path.isfile(VAULT_DEPLOY_KEY):
        os.makedirs(os.path.dirname(VAULT_DEPLOY_KEY), exist_ok=True)
        r = subprocess.run(
            ['ssh-keygen', '-t', 'ed25519', '-N', '', '-C', 'pif-dashboard-vault',
             '-f', VAULT_DEPLOY_KEY],
            capture_output=True, text=True, timeout=30
        )
        if r.returncode != 0:
            return jsonify({'ok': False, 'error': r.stderr.strip()}), 500
    try:
        with open(pub_path, 'r', encoding='utf-8') as f:
            pubkey = f.read().strip()
    except OSError as e:
        return jsonify({'ok': False, 'error': str(e)}), 500
    return jsonify({'ok': True, 'public_key': pubkey,
                    'hint': 'GitHub -> Urs1470/knowledge -> Settings -> Deploy keys -> Add deploy key'})


_REF_GIT = re.compile(r'[A-Za-z0-9_][A-Za-z0-9._/-]{0,99}')


def _ref_git_valid(branch):
    """Numele unui branch, ca submultime stricta a `git check-ref-format`: fara `-` la inceput
    (git l-ar citi ca optiune, de ex. `--upload-pack=<comanda>`), fara `..`, `//`, `/` sau `.` la
    capat, fara `.lock`. Nu primeste nimic din ce are nevoie shell-ul sau revizia (`@{`, `~`, `^`)."""
    return (isinstance(branch, str) and _REF_GIT.fullmatch(branch) is not None
            and '..' not in branch and '//' not in branch
            and not branch.endswith(('/', '.', '.lock')) and '/.' not in branch)


@obsidian_bp.route('/api/obsidian/vault-sync', methods=['POST'])
@login_required
def obsidian_vault_sync():
    """Clone (first run) or update (fetch + reset --hard) the vault git repo on
    this server, then point obsidian_vault_path at it if unset/invalid. The
    server copy is a read-only mirror — reset --hard is always safe here.
    Body (all optional): {repo_url, dest, branch}. `repo_url` si `dest` pot fi doar valorile
    configurate (nimeni nu trimite altele), iar `branch` trebuie sa fie un nume de ref git."""
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict) or not all(
            isinstance(data.get(k) or '', str) for k in ('repo_url', 'dest', 'branch')):
        return jsonify({'ok': False, 'error': 'Corp invalid: repo_url, dest si branch sunt text'}), 400
    repo = (data.get('repo_url') or _default_vault_repo()).strip()
    dest = os.path.expanduser((data.get('dest') or DEFAULT_VAULT_DEST).strip())
    branch = (data.get('branch') or DEFAULT_VAULT_BRANCH).strip()
    if repo not in (DEFAULT_VAULT_REPO_HTTPS, DEFAULT_VAULT_REPO_SSH):
        return jsonify({'ok': False, 'error': 'repo_url: doar repo-ul configurat'}), 400
    if os.path.normpath(dest) != os.path.normpath(os.path.expanduser(DEFAULT_VAULT_DEST)):
        return jsonify({'ok': False, 'error': 'dest: doar folderul configurat'}), 400
    if not _ref_git_valid(branch):
        return jsonify({'ok': False, 'error': 'branch: nume de ref git invalid'}), 400
    steps = []

    try:
        if os.path.isdir(os.path.join(dest, '.git')):
            action = 'pull'
            # Self-heal: aliniază remote-ul la URL-ul curent (repo-ul a fost
            # redenumit Knowledge -> knowledge; redirectul GitHub merge, dar
            # URL-ul vechi rămâne în .git/config la clonele existente).
            rc0, cur, _e = _git(['config', 'remote.origin.url'], cwd=dest)
            if rc0 == 0 and cur != repo:
                _git(['remote', 'set-url', 'origin', repo], cwd=dest)
                steps.append(f'remote set-url: {cur} -> {repo}')
            rc, out, err = _fetch_vault(branch, dest)
            steps.append(f'fetch: rc={rc} {err or out}')
            if rc == 0:
                rc, out, err = _git(['reset', '--hard', f'origin/{branch}'], cwd=dest)
                steps.append(f'reset: rc={rc} {err or out}')
        else:
            action = 'clone'        # clone-ul ramane `--depth 1`: nu exista FETCH_HEAD, deci primul acces la vault face fetch-ul care il adanceste
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            rc, out, err = _git(['clone', '--depth', '1', '--branch', branch, '--', repo, dest])
            steps.append(f'clone: rc={rc} {err or out}')
            if rc != 0:  # probabil auth pe repo privat — reîncearcă cu credențialele repo-ului dashboard
                creds = _dashboard_git_credentials()
                if creds:
                    auth_repo = repo.replace('https://', f'https://{creds}@', 1)
                    rc, out, err = _git(['clone', '--depth', '1', '--branch', branch, '--', auth_repo, dest])
                    steps.append(f'clone(cu credentialele repo-ului dashboard): rc={rc} {err or out}')
    except subprocess.TimeoutExpired:
        return jsonify({'ok': False, 'error': 'git a depășit timeout-ul', 'steps': steps}), 500
    except Exception as e:
        return jsonify({'ok': False, 'error': _scrub_secrets(str(e)), 'steps': steps}), 500

    if rc != 0:
        return jsonify({'ok': False, 'action': action, 'steps': steps}), 500

    # Point the vault at the fresh clone if the current setting is unset/broken.
    current = (get_app_setting(OBSIDIAN_SETTING_KEY) or '').strip()
    if not current or not os.path.isdir(current):
        set_app_setting(OBSIDIAN_SETTING_KEY, dest)
        steps.append(f'obsidian_vault_path -> {dest}')
    _obsidian_cache.update({'path': None, 'sig': None, 'notes': None})

    return jsonify({'ok': True, 'action': action, 'dest': dest, 'steps': steps,
                    'vault': _obsidian_config_dict()})


def _obsidian_safe_dir(vault, rel):
    """Resolve a vault-relative FOLDER path safely (path-traversal safe).
    Returns an absolute dir path only if it stays inside the vault."""
    if not vault or not rel:
        return None
    rel = str(rel).replace('\\', '/').strip('/')
    candidate = os.path.realpath(os.path.join(vault, rel))
    vault_real = os.path.realpath(vault)
    inside = candidate == vault_real or candidate.startswith(vault_real + os.sep)
    if not inside or not os.path.isdir(candidate):
        return None
    return candidate


@obsidian_bp.route('/api/proiecte/<project_id>/wiki', methods=['GET'])
@login_required
def project_wiki_notes(project_id):
    """List the .md notes in the project's linked vault folder (proiecte.vault_folder,
    e.g. 'wiki/job/projects/imsat-biochem-podari'). Content is fetched per-note via
    GET /api/vault/note?path=<rel>. Bypasses the top-level folder
    filter (that filter is for the study-notes browser, not for project wikis)."""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT vault_folder FROM proiecte WHERE id = ?', (project_id,))
    row = cursor.fetchone()
    conn.close()
    if row is None:
        return jsonify({'error': 'Project not found'}), 404

    folder = (row['vault_folder'] or '').strip().replace('\\', '/').strip('/')
    vault = _obsidian_vault()
    result = {
        'configured': vault is not None,
        'folder': folder or None,
        'valid': False,
        'notes': [],
    }
    if not folder or not vault:
        return jsonify(result)

    _maybe_refresh_vault(vault)
    absdir = _obsidian_safe_dir(vault, folder)
    if not absdir:
        return jsonify(result)  # folder set but missing on this vault copy

    vault_real = os.path.realpath(vault)
    notes = []
    for root, dirs, files in os.walk(absdir):
        dirs[:] = [d for d in dirs if d not in _OBSIDIAN_SKIP_DIRS and not d.startswith('.')]
        for fname in files:
            if not fname.lower().endswith('.md'):
                continue
            abspath = os.path.join(root, fname)
            try:
                st = os.stat(abspath)
            except OSError:
                continue
            rel = os.path.relpath(abspath, vault_real).replace('\\', '/')
            notes.append({
                'path': rel,
                'title': fname[:-3],
                'folder': os.path.dirname(rel),
                'mtime': st.st_mtime,
                'size': st.st_size,
            })
    # README first, then shallow-before-deep, then alphabetical.
    notes.sort(key=lambda n: (n['title'].lower() != 'readme',
                              n['path'].count('/'), n['path'].lower()))
    result.update({'valid': True, 'notes': notes})
    return jsonify(result)


VAULT_COMMIT_AUTHOR = ['-c', 'user.name=PIF Dashboard',
                       '-c', 'user.email=101929685+Urs1470@users.noreply.github.com']


def sync_project_frontmatter(vault_folder, fields):
    """Dashboard -> wiki: mirror project fields (status) into the
    frontmatter of the project's README in the vault, then commit + push.
    Fire-and-forget (daemon thread) and best-effort: a failure never breaks the
    API call that triggered it — the next sync attempt self-corrects. This is
    what keeps the wiki from going stale when the project is updated from the
    app (e.g. on-site, from the phone)."""
    folder = (vault_folder or '').strip().replace('\\', '/').strip('/')
    # O valoare = o linie de frontmatter: orice spatiu alb (si newline-urile, `\r`, U+2028) se
    # strange intr-un singur spatiu, ca un text liber sa nu poata inchide frontmatter-ul si sa
    # scrie in README (se comite si se impinge in Knowledge).
    updates = {k: ' '.join(str(v).split()) for k, v in (fields or {}).items() if v is not None}
    updates = {k: v for k, v in updates.items() if v}
    if not folder or not updates:
        return

    def _work():
        try:
            vault = _obsidian_vault()
            if not vault:
                return
            is_git = os.path.isdir(os.path.join(vault, '.git'))
            if is_git:
                rc, _o, _e = _fetch_vault(DEFAULT_VAULT_BRANCH, vault)
                if rc == 0:
                    _git(['reset', '--hard', f'origin/{DEFAULT_VAULT_BRANCH}'], cwd=vault)
            absdir = _obsidian_safe_dir(vault, folder)
            if not absdir:
                return
            readme = os.path.join(absdir, 'README.md')
            if not os.path.isfile(readme):
                return
            with open(readme, 'r', encoding='utf-8') as fh:
                content = fh.read()
            if not content.startswith('---\n'):
                return  # fără frontmatter — nu inventăm unul din fundal
            end = content.find('\n---\n', 4)
            if end == -1:
                return
            fm_lines = content[4:end].split('\n')
            changed = False
            for key, val in updates.items():
                line = f'{key}: {val}'
                for i, existing in enumerate(fm_lines):
                    if existing.startswith(key + ':'):
                        if existing != line:
                            fm_lines[i] = line
                            changed = True
                        break
                else:
                    fm_lines.append(line)
                    changed = True
            if not changed:
                return
            new_content = '---\n' + '\n'.join(fm_lines) + content[end:]
            with open(readme, 'w', encoding='utf-8', newline='\n') as fh:
                fh.write(new_content)
            if is_git:
                rel = f'{folder}/README.md'
                rc, _o, _e = _git(['add', '--', rel], cwd=vault)
                if rc == 0:
                    rc, out, err = _git(VAULT_COMMIT_AUTHOR + ['commit', '-m',
                                        f'dashboard: sync frontmatter {folder.rsplit("/", 1)[-1]}'], cwd=vault)
                    if rc == 0:
                        rc, out, err = _git(['push', 'origin', f'HEAD:{DEFAULT_VAULT_BRANCH}'], cwd=vault)
                if rc != 0:
                    _git(['reset', '--hard', f'origin/{DEFAULT_VAULT_BRANCH}'], cwd=vault)
            _obsidian_cache.update({'path': None, 'sig': None, 'notes': None})
        except Exception:
            pass  # best-effort — următorul update reîncearcă

    threading.Thread(target=_work, daemon=True).start()


# `PUT /api/obsidian/note` (editarea unei note din vault, cu commit si push in Knowledge) a plecat
# pe 2026-10-03: nu-l mai chema nimic dupa retragerea interfetei vechi, iar Torqa doar citeste
# wiki-ul. Din 2026-12-06 pleaca si `GET /api/obsidian/note`: nota se citeste doar prin `GET /api/vault/note` (`blueprints/vault.py`).
