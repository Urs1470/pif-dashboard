# Cititorul de vault din Torqa: arborele notelor, o nota, cautarea, termenii din manuale si ORICE fisier al vault-ului
# (PDF-uri din `raw/`, imagini, documente Office, texte, arhive, atasamentele din firul asistentului), ca in Obsidian.
#
# Sursa e oglinda git a vault-ului Knowledge de pe server (`~/Projects/Knowledge`, `obsidian_vault_path`; vezi
# `blueprints/obsidian.py`). `raw/` din oglinda e o LEGATURA spre folderul Insync (18 GB de manuale): realpath-ul unui fisier
# de acolo iese din radacina oglinzii, deci o cale e buna daca realpath-ul ei sta in radacina SAU in `realpath(oglinda/raw)`.
#
# Rute (toate GET; scope-ul fiecareia in `docs/decizii/2026-12-05-cititor-vault.md` si in SCHEMA_REFERENCE.md):
#   /api/vault/tree               fisierele .md urmarite de git, {path, title, size, mtime} (`notes`), plus `files` (orice alt fisier
#                                 urmarit de git, cu orice extensie sau fara, fara componente ascunse); cache pe commit-ul HEAD
#   /api/vault/raw?dir=           raw/ dupa DISC: foldere cu numar de fisiere si fisiere cu size de pe disc; manifestul
#                                 (references/data/raw-manifest.jsonl) doar adauga pagini, doc, rev (null daca lipsesc)
#   /api/vault/note?path=         o nota: {path, title, content, mtime}
#   /api/vault/search?q&kind&n    `tools/vaultq.py` din oglinda, parsat
#   /api/vault/term?q&family&n    `tools/kb.py find --json` din oglinda: claims, noduri de cuprins, pagini din manuale
#   /api/vault/link?path=         URL semnat (2 ore) pentru un fisier din oglinda; `?src=asistent&id=a_...` pentru un atasament
#   /vault-file/<cale>            fisierul (orice extensiune), cu Range (206); in afara lui /api/, deci fara limita de cereri
#   /pdfjs/<cale>                 viewerul pdf.js vendorizat (`vendor/pdfjs/`), cod static, public
#   /katex/<cale>, /mermaid/<cale>  KaTeX si Mermaid vendorizate (`vendor/katex/`, `vendor/mermaid/`), publice, cu CORS pentru originile din cors.py
#
# Acces: login_required (sesiune sau Bearer) pe /api/vault/*. Sesiunea si tokenul de masina vad tot; tokenul de dispozitiv
# nu vede ce e pe lista de excluderi (`_exclus`, obsidian.py), la TOATE rutele, pe calea reala si inainte de `isfile`.
# Dispozitivul doar citeste (`utils.DEVICE_TOKEN_READ_ONLY_PREFIX`). `/vault-file/` accepta, in ordinea asta: o semnatura valida
# (emisa de /api/vault/link, poarta scope-ul celui care a cerut-o), sesiunea, un Bearer valid. O semnatura prezenta dar gresita
# sau expirata da 403 fara sa incerce restul.
#
# Tipul servit: EXT_PERMISE (pdf, imagini, Office) ca pana acum; extensiile din EXT_TEXT si `md` ies `text/plain; charset=utf-8`, inline
# (HTML si scripturile se vad ca text, nu se executa); orice altceva (exe, zip, dwg, fara extensie) iese `application/octet-stream`,
# `Content-Disposition: attachment`. Orice raspuns care nu e imagine/PDF sau Office primeste `Content-Security-Policy: sandbox`; `nosniff` peste tot.
#
# Documentele Office (doc, docx, odt, rtf, xls, xlsx, xlsm, ods, csv, ppt, pptx, odp) se deschid in viewer ca PDF, convertit
# cu LibreOffice headless la prima cerere (`?f=pdf` in URL-ul semnat), cache pe sha256 in `uploads/vault-cache/`. Originalul
# ramane descarcabil (`Content-Disposition: attachment`). Fara `soffice` pe server: 501, iar originalul merge.
# Erori: {'error': text, 'code': cod stabil}, ca restul API-ului (+ `code`); un rand de log pe cerere esuata.

import hashlib
import hmac
import json
import logging
import os
import posixpath
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from pathlib import Path

from flask import Blueprint, current_app, jsonify, request, send_file, session
from werkzeug.security import safe_join

from blueprints.asistent import (
    EXTENSII_ATASAMENT, _RE_ATASAMENT, _gaseste_atasament, _info_dupa_cale,
)
from blueprints.obsidian import (
    _filtru_exclus, _git_env, _maybe_refresh_vault, _nota_raspuns, _obsidian_vault, _este_dispozitiv,
    _rel_oglinda,
)
from blueprints.torqa_web import TIPURI, TIP_IMPLICIT
from cors import ORIGINI
from utils import UPLOAD_FOLDER, login_required, scope_token_cerere

logger = logging.getLogger('pif_dashboard')

vault_bp = Blueprint('vault', __name__)

# --------------------------------------------------------------------------- constante

TIMEOUT_SCRIPT = 25                  # secunde pe un script (vault-mcp: 25; ElevenLabs asteapta 30)
MAX_Q = 200
KINDURI = ('job', 'personal', 'notes', 'references', 'inbox')           # `--kind` din tools/vaultq.py (ZONE)
RE_FAMILIE = re.compile(r'^[a-z0-9][a-z0-9-]{1,60}$')                   # ca in vault-mcp (`_FAM`)
VALABILITATE_LINK_S = 2 * 3600
MAX_CALE = 1024

EXT_DIRECTE = {'pdf': 'application/pdf', 'png': 'image/png', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg',
               'gif': 'image/gif', 'webp': 'image/webp', 'svg': 'image/svg+xml'}
EXT_OFFICE = {
    'doc': 'application/msword',
    'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'odt': 'application/vnd.oasis.opendocument.text',
    'rtf': 'application/rtf',
    'xls': 'application/vnd.ms-excel',
    'xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    'xlsm': 'application/vnd.ms-excel.sheet.macroEnabled.12',
    'ods': 'application/vnd.oasis.opendocument.spreadsheet',
    'csv': 'text/csv',
    'ppt': 'application/vnd.ms-powerpoint',
    'pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    'odp': 'application/vnd.oasis.opendocument.presentation',
}
EXT_PERMISE = {**EXT_DIRECTE, **EXT_OFFICE}      # extensiile cu tip propriu; restul: text (EXT_TEXT) sau octet-stream
# Se servesc ca `text/plain; charset=utf-8`, inline: orice se citeste ca text, nimic nu se executa pe originea serverului (html, js, xml).
EXT_TEXT = frozenset((
    'md', 'txt', 'log', 'json', 'jsonl', 'ndjson', 'py', 'ps1', 'psm1', 'sh', 'bash', 'js', 'mjs', 'cjs', 'ts', 'cs', 'csproj', 'sln',
    'xml', 'yaml', 'yml', 'toml', 'ini', 'cfg', 'conf', 'config', 'properties', 'bat', 'cmd', 'sql', 'css', 'html', 'htm', 'diff',
    'patch', 'service', 'timer', 'opml', 'bas', 'vb', 'm', 'tex', 'srt'))
TIP_TEXT = 'text/plain; charset=utf-8'
TIP_BINAR = 'application/octet-stream'
SURSE = ('vault', 'asistent')

DIR_VENDOR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'vendor')
DIR_PDFJS = os.path.join(DIR_VENDOR, 'pdfjs')
DIR_KATEX = os.path.join(DIR_VENDOR, 'katex')
DIR_MERMAID = os.path.join(DIR_VENDOR, 'mermaid')
DIR_CACHE = os.path.join(UPLOAD_FOLDER, 'vault-cache')       # conversiile Office; in afara oglinzii si a git-ului

# Politica viewerului pdf.js: cea din `viewer.html` (meta), cu `connect-src` stans la aceeasi origine si cu `frame-ancestors`:
# Torqa web (aceeasi origine) il pune in iframe, iar aplicatia Android ruleaza pe `https://localhost` / `capacitor://localhost`
# (aceleasi origini ca in `cors.py`). E cod static fara date, deci a-l putea incadra o pagina de pe acele origini nu da nimic.
CSP_PDFJS = (
    "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; style-src 'self'; "
    "img-src 'self' blob: data:; media-src blob:; font-src 'self' data:; connect-src 'self' blob: data:; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'self' " + ' '.join(sorted(ORIGINI))
)
CACHE_PDFJS = 'public, max-age=86400'
# viewer.html se revalideaza la fiecare deschidere (ETag, de obicei 304): el poarta versiunea puntii (`torqa-bridge.js?v=`), iar
# Cloudflare si WebView-ul tin restul lui `/pdfjs/` o zi, deci fara versiune o punte noua ar ajunge abia a doua zi
CACHE_VIEWER = 'no-cache'
PUNTEA_PDFJS = ('torqa-bridge.js', 'torqa-bridge.css')
_viewer_versionat = {'cheie': None, 'corp': b'', 'etag': ''}
CACHE_BIBLIOTECI = 'public, max-age=604800'     # KaTeX/Mermaid: 7 zile + ETag; o versiune noua schimba continutul, README-ul spune ce versiune e
CACHE_FISIER = 'private, max-age=3600'


class Refuz(Exception):
    def __init__(self, status, code, mesaj):
        super().__init__(mesaj)
        self.status, self.code, self.mesaj = status, code, mesaj


def _eroare(status, code, mesaj, **antete):
    """Forma de eroare a depozitului (`{'error': text}`) plus `code`, stabil; un rand de log cu ruta si statusul."""
    logger.warning('vault: %s %s -> %d %s', request.method, request.path, status, code)
    raspuns = jsonify({'error': mesaj, 'code': code})
    raspuns.status_code = status
    for k, v in antete.items():
        raspuns.headers[k.replace('_', '-')] = str(v)
    return raspuns


def _refuz(e):
    return _eroare(e.status, e.code, e.mesaj)


def _vault_sau_eroare():
    vault = _obsidian_vault()
    if not vault:
        raise Refuz(400, 'vault_neconfigurat', 'Vault Obsidian neconfigurat')
    return vault


# --------------------------------------------------------------------------- subprocese (vaultq, kb)

_semafor_script = threading.BoundedSemaphore(3)


def _env_minim():
    """Mediul scripturilor vault-ului: fara tokenuri, PIN sau cheia sesiunii (nu au ce cauta acolo)."""
    cheie = ('PATH', 'HOME', 'LANG', 'LC_ALL', 'TMPDIR', 'TEMP', 'TMP', 'SYSTEMROOT', 'USERPROFILE')
    env = {k: os.environ[k] for k in cheie if k in os.environ}
    env.update(PYTHONUTF8='1', PYTHONIOENCODING='utf-8')
    return env


def _ruleaza_script(vault, argv):
    """Rularea unui script din oglinda (cwd = oglinda, ca in vault-mcp). `-s`, nu `-I`: memq.py importa autopull.py de langa el.
    Intoarce (cod, stdout, stderr). Cel mult 3 odata pe worker; a patra asteapta 5 s si primeste 503."""
    if not _semafor_script.acquire(timeout=5):
        raise Refuz(503, 'ocupat', 'Cautarea e ocupata, reincearca')
    try:
        p = subprocess.run([sys.executable, '-s', *argv], cwd=vault, capture_output=True, text=True, encoding='utf-8',
                           errors='replace', timeout=TIMEOUT_SCRIPT, env=_env_minim())
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        raise Refuz(504, 'timeout', 'Cautarea a depasit %d s' % TIMEOUT_SCRIPT) from None
    except OSError:
        logger.exception('vault: scriptul nu a pornit')
        raise Refuz(502, 'cautare_esuata', 'Cautarea nu a putut porni') from None
    finally:
        _semafor_script.release()


def _intreg(valoare, implicit, minim, maxim, nume):
    if valoare is None or valoare == '':
        return implicit
    try:
        n = int(valoare)
    except (TypeError, ValueError):
        raise Refuz(400, 'parametru_invalid', '%s trebuie sa fie un numar intreg' % nume) from None
    return max(minim, min(n, maxim))


def _interogare():
    q = (request.args.get('q') or '').strip()
    if not q:
        raise Refuz(400, 'lipseste_q', 'q lipseste')
    if len(q) > MAX_Q or any(ord(c) < 32 for c in q):
        raise Refuz(400, 'q_invalid', 'q: cel mult %d de caractere, fara caractere de control' % MAX_Q)
    return q


def _cale_din_rezultat(cale):
    """Calea unui rezultat, normalizata (`/`, fara `./`), sau None daca arata ca o iesire din vault (nu se arata)."""
    cale = str(cale or '').replace('\\', '/')
    parti = [p for p in cale.split('/') if p and p != '.']
    if not parti or cale.startswith('/') or re.match(r'^[A-Za-z]:', cale) or '..' in parti:
        return None
    return '/'.join(parti)


_HDR = re.compile(r'^\s*\[(?P<zona>[\w-]+)[^\]]*\]\s+(?P<titlu>.+?)\s*$')      # din vault-mcp (parse_hits)
_LOC = re.compile(r'^\s+(?P<cale>[^\s:][^\s]*?):(?P<linie>\d+)\s*$')


def _parseaza_vaultq(out):
    """Rezultatele din vaultq: ` [zona] Titlu`, `    cale:linie`, `    fragment` (cu `>>potrivire<<`)."""
    hituri, cur = [], None
    for linie in out.splitlines():
        h = _HDR.match(linie)
        if h and not linie.startswith('    '):
            cur = {'zone': h['zona'], 'title': h['titlu']}
            hituri.append(cur)
            continue
        if cur is None:
            continue
        loc = _LOC.match(linie)
        if loc and 'path' not in cur:
            cur['path'], cur['line'] = loc['cale'], int(loc['linie'])
        elif linie.strip() and 'path' in cur and 'snippet' not in cur:
            cur['snippet'] = linie.strip().replace('>>', '').replace('<<', '')
    return [h for h in hituri if 'path' in h]


@vault_bp.route('/api/vault/search', methods=['GET'])
@login_required
def vault_search():
    try:
        vault = _vault_sau_eroare()
        q = _interogare()
        kind = request.args.get('kind') or None
        if kind is not None and kind not in KINDURI:
            raise Refuz(400, 'kind_invalid', 'kind: una dintre %s' % ', '.join(KINDURI))
        n = _intreg(request.args.get('n'), 8, 1, 25, 'n')
        # `--` inaintea interogarii: un q care incepe cu `-` (`--build`) nu e luat drept optiune.
        argv = ['tools/vaultq.py', '-n', str(min(n * 3, 75))] + (['--kind', kind] if kind else []) + ['--', q]
        cod, out, err = _ruleaza_script(vault, argv)
    except Refuz as e:
        return _refuz(e)
    if cod not in (0, 1):
        logger.warning('vault: vaultq a iesit cu %s: %s', cod, err.strip()[-200:])
        return _eroare(502, 'cautare_esuata', 'vaultq a esuat')
    exclus = _filtru_exclus(vault) if _este_dispozitiv() else None
    rezultate = []
    for h in _parseaza_vaultq(out):
        cale = _cale_din_rezultat(h['path'])
        if cale is None or (exclus and _exclus_real(vault, exclus, cale)):
            continue
        rezultate.append({'path': cale, 'line': h['line'], 'title': h['title'], 'snippet': h.get('snippet', ''),
                          'zone': h['zone']})
        if len(rezultate) >= n:
            break
    return jsonify({'query': q, 'count': len(rezultate), 'results': rezultate})


def _exclus_real(vault, exclus, cale):
    """True daca o cale din rezultate (relativa la oglinda) e exclusa ca TEXT sau ca CALE REALA: vaultq indexeaza si legaturile
    simbolice (os.walk), iar o legatura dintr-un folder permis spre unul exclus ar scoate continutul in fragment. O cale a carei
    realpath iese din oglinda (si din `raw/`) nu se arata. Ca `_nota_raspuns`: se incearca ambele forme."""
    if exclus(cale):
        return True
    real = os.path.realpath(os.path.join(os.path.realpath(vault), *cale.split('/')))
    rel_real = _rel_oglinda(vault, real)
    return rel_real is None or exclus(rel_real)


def _scurt(text, k):
    text = ' '.join(str(text or '').split())
    return text if len(text) <= k else text[:k - 1] + '…'


@vault_bp.route('/api/vault/term', methods=['GET'])
@login_required
def vault_term():
    """Termen in manuale: `kb.py find`. `kb.py find` cere `--family` (sau `--pdf`): fara familie nu are unde sa caute (cod 2)."""
    try:
        vault = _vault_sau_eroare()
        q = _interogare()
        familie = (request.args.get('family') or '').strip().lower()
        if not familie:
            raise Refuz(400, 'lipseste_family', 'family lipseste (kb.py find cauta doar intr-o familie de echipament)')
        if not RE_FAMILIE.match(familie):
            raise Refuz(400, 'family_invalid', 'family: litere mici, cifre si cratime')
        n = _intreg(request.args.get('n'), 5, 1, 20, 'n')
        argv = ['tools/kb.py', 'find', '--family', familie, '--limit', str(n), '--json', '-q', '--', q]
        cod, out, err = _ruleaza_script(vault, argv)
    except Refuz as e:
        return _refuz(e)
    if cod == 2:
        return _eroare(400, 'familie_necunoscuta', 'familie necunoscuta: %s' % familie)
    if cod not in (0, 1):
        logger.warning('vault: kb.py a iesit cu %s: %s', cod, err.strip()[-200:])
        return _eroare(502, 'cautare_esuata', 'kb.py a esuat')
    try:
        date = json.loads(out) if out.strip() else {}
        if not isinstance(date, dict):
            raise ValueError
    except ValueError:
        return _eroare(502, 'raspuns_invalid', 'kb.py n-a dat JSON')
    exclus = _filtru_exclus(vault) if _este_dispozitiv() else None

    def pdf(x):
        """`raw/<path>`; None daca nu e PDF, iese din raw/ sau e exclus."""
        cale = _cale_din_rezultat(x.get('path'))
        if cale is None or not cale.lower().endswith('.pdf'):
            return None
        cale = cale if cale.startswith('raw/') else 'raw/' + cale
        return None if exclus and _exclus_real(vault, exclus, cale) else cale

    rezultate = []
    for c in date.get('claims') or []:
        cale = pdf(c)
        if cale is None:
            continue
        f = c.get('fields') or {}
        rezultate.append({
            'kind': 'claim', 'pdf': cale, 'page': c.get('page'), 'doc': c.get('doc'), 'rev': c.get('rev'),
            'key': c.get('key'), 'snippet': _scurt('%s %s %s' % (c.get('key') or '', f.get('name') or '', f.get('description') or ''), 260),
            'tier': c.get('tier'), 'verified': bool(c.get('usable')), 'fw': c.get('fw')})
    for x in date.get('nodes') or []:
        cale = pdf(x)
        if cale is None:
            continue
        rezultate.append({
            'kind': 'node', 'pdf': cale, 'page': x.get('page'), 'page_end': x.get('page_end'), 'doc': x.get('doc'),
            'rev': x.get('rev'), 'title': x.get('title'), 'trail': ' › '.join(x.get('trail') or []),
            'snippet': _scurt(x.get('summary'), 260), 'verified': False, 'fw': x.get('fw')})
    for x in date.get('pages') or []:
        cale = pdf(x)
        if cale is None:
            continue
        rezultate.append({
            'kind': 'page', 'pdf': cale, 'page': x.get('page'), 'doc': x.get('doc'), 'rev': x.get('rev'),
            'snippet': _scurt(x.get('snippet'), 300), 'ocr': bool(x.get('ocr')), 'verified': False, 'fw': x.get('fw')})
    return jsonify({'query': q, 'family': familie, 'count': len(rezultate), 'results': rezultate})


# --------------------------------------------------------------------------- arbore si nota

_tree_lock = threading.Lock()
_tree_cache = {'vault': None, 'commit': None, 'notes': None, 'files': None}
_RE_TITLU = re.compile(r'^#{1,6}\s+(.+?)\s*#*\s*$')


def _git_octeti(vault, args):
    try:
        r = subprocess.run(['git'] + args, cwd=vault, capture_output=True, timeout=30, env=_git_env())
    except (OSError, subprocess.TimeoutExpired):
        raise Refuz(503, 'vault_fara_git', 'git nu raspunde in oglinda vault-ului') from None
    if r.returncode != 0:
        raise Refuz(503, 'vault_fara_git', 'Oglinda vault-ului nu e un depozit git')
    return r.stdout


def _titlu(cale, implicit):
    """Primul heading din primii 4 KB (dupa frontmatter), altfel `implicit` (numele fisierului)."""
    try:
        with open(cale, 'rb') as fh:
            text = fh.read(4096).decode('utf-8', errors='ignore')
    except OSError:
        return implicit
    linii = text.splitlines()
    i = 0
    if linii and linii[0].strip() == '---':
        for j in range(1, len(linii)):
            if linii[j].strip() == '---':
                i = j + 1
                break
    for linie in linii[i:]:
        m = _RE_TITLU.match(linie)
        if m:
            return m.group(1)
    return implicit


def _arbore(vault):
    """(commit HEAD, note, fisiere) pentru ce urmareste git, fara legaturi simbolice. `note`: [{path, title, size, mtime}] pentru
    `.md`; `fisiere`: [{path, name, ext, size, mtime}] pentru orice alt fisier (orice extensie, si fara; `ext` e '' fara), in afara celor
    cu o componenta ascunsa (`/vault-file/` le refuza oricum). Cache pe commit; titlurile se pastreaza si peste commit-uri cat fisierul
    are aceeasi data si marime."""
    commit = _git_octeti(vault, ['rev-parse', 'HEAD']).decode('ascii', 'replace').strip()
    with _tree_lock:
        c = _tree_cache
        if c['vault'] == vault and c['commit'] == commit and c['notes'] is not None:
            return commit, c['notes'], c['files']
        brut = _git_octeti(vault, ['-c', 'core.quotepath=off', 'ls-files', '-z'])
        vechi = {n['path']: n for n in (c['notes'] or [])} if c['vault'] == vault else {}
        note = []
        fisiere = []
        for bucata in brut.split(b'\0'):
            if not bucata:
                continue
            try:
                rel = bucata.decode('utf-8')
            except UnicodeDecodeError:
                continue
            ext = _extensie(rel)
            if ext != 'md' and (any(p.startswith('.') for p in rel.split('/')) or len(rel) > MAX_CALE
                                or any(ord(ch) < 32 for ch in rel)):       # caile pe care `/vault-file/` le-ar refuza
                continue
            cale = os.path.join(vault, *rel.split('/'))
            try:
                st = os.lstat(cale)
            except OSError:
                continue
            if not stat.S_ISREG(st.st_mode):
                continue
            if ext != 'md':
                fisiere.append({'path': rel, 'name': posixpath.basename(rel), 'ext': ext, 'size': st.st_size, 'mtime': st.st_mtime})
                continue
            titlu = None
            v = vechi.get(rel)
            if v and v['mtime'] == st.st_mtime and v['size'] == st.st_size:
                titlu = v['title']
            if titlu is None:
                titlu = _titlu(cale, os.path.basename(rel)[:-3])
            note.append({'path': rel, 'title': titlu, 'size': st.st_size, 'mtime': st.st_mtime})
        note.sort(key=lambda n: n['path'].lower())
        fisiere.sort(key=lambda n: n['path'].lower())
        c.update({'vault': vault, 'commit': commit, 'notes': note, 'files': fisiere})
        return commit, note, fisiere


@vault_bp.route('/api/vault/tree', methods=['GET'])
@login_required
def vault_tree():
    try:
        vault = _vault_sau_eroare()
        _maybe_refresh_vault(vault)
        commit, note, fisiere = _arbore(vault)
    except Refuz as e:
        return _refuz(e)
    dispozitiv = _este_dispozitiv()
    if dispozitiv:
        exclus = _filtru_exclus(vault)
        note = [n for n in note if not exclus(n['path'])]
        fisiere = [n for n in fisiere if not exclus(n['path'])]
    raspuns = jsonify({'commit': commit, 'count': len(note), 'notes': note, 'file_count': len(fisiere), 'files': fisiere})
    # ETag = commit + cine cere + lista de excluderi de acum (caile ramase): 304 daca nu s-a schimbat nimic.
    amprenta = hashlib.sha256(('%s|%s|' % (commit, dispozitiv) + '\0'.join(n['path'] for n in note)
                               + '\1' + '\0'.join(n['path'] for n in fisiere)).encode('utf-8')).hexdigest()[:24]
    raspuns.set_etag(amprenta)
    raspuns.headers['Cache-Control'] = 'private, no-cache'
    return raspuns.make_conditional(request)


# --------------------------------------------------------------------------- raw/ dupa disc

MANIFEST_RAW = 'references/data/raw-manifest.jsonl'     # un rand pe fisier din raw/: path (relativ la raw/), size, kind, pages, doc, rev
VERIFICARE_DISC_S = 60                                 # cat tine lista „exista pe disc" inainte sa fie parcursa din nou
_manifest_lock = threading.Lock()
# `disc`: fisierele de pe disc, fara metadate; `meta`: {'raw/<cale>': {pages, doc, rev}} din manifest; `existente`: cele doua unite
_manifest_cache = {'vault': None, 'sig': None, 'meta': None, 'disc': None, 'existente': None, 'verificat': 0.0}
_filtrat_cache = {'cheie': None, 'lista': None}        # lista filtrata pentru dispozitiv: (vault, sig, verificat, reguli) -> randuri


def _parcurge_raw(vault):
    """Fisierele de sub `realpath(oglinda/raw)` DE PE DISC, ca [{path: 'raw/<cale>', name, ext, size}]: orice fisier obisnuit, orice
    extensie, fara componente ascunse si fara nume pe care `/vault-file/` nu le-ar accepta (caractere de control, peste MAX_CALE, ce nu
    se scrie in UTF-8). Folderele-legatura nu se urmaresc. O legatura spre un FISIER intra doar daca realpath-ul ei sta in oglinda sau in
    `raw/` si fara componente ascunse, adica exact regula lui `_rezolva_vault`; marimea e a tintei. Nu citeste continutul niciunui fisier."""
    raiz = os.path.realpath(os.path.join(vault, 'raw'))
    iesire = []
    stiva = [(raiz, '')]
    while stiva:
        dir_, prefix = stiva.pop()
        try:
            intrari = list(os.scandir(dir_))
        except OSError:
            continue
        for e in intrari:
            nume = e.name
            if nume.startswith('.') or any(ord(ch) < 32 for ch in nume):
                continue
            rel = prefix + nume
            if len('raw/' + rel) > MAX_CALE:
                continue
            try:
                rel.encode('utf-8')
                if e.is_symlink():
                    real = os.path.realpath(e.path)
                    rel_real = _rel_oglinda(vault, real)
                    if rel_real is None or any(p.startswith('.') for p in rel_real.split('/')) or not os.path.isfile(real):
                        continue
                    marime = os.stat(real).st_size
                elif e.is_dir(follow_symlinks=False):
                    stiva.append((e.path, rel + '/'))
                    continue
                elif e.is_file(follow_symlinks=False):
                    marime = e.stat(follow_symlinks=False).st_size
                else:
                    continue
            except (OSError, UnicodeEncodeError):
                continue
            iesire.append({'path': 'raw/' + rel, 'name': nume, 'ext': _extensie(nume), 'size': marime})
    return iesire


def _citeste_manifest(real):
    """{'raw/<cale normalizata>': {pages, doc, rev}}; primul rand al unei cai ramane (`fam//a.pdf` si `fam/a.pdf` sunt acelasi fisier)."""
    meta = {}
    with open(real, 'r', encoding='utf-8', errors='replace') as fh:
        for linie in fh:
            try:
                r = json.loads(linie)
            except ValueError:
                continue
            p = r.get('path') if isinstance(r, dict) else None
            if not isinstance(p, str):
                continue
            parti = [x for x in p.replace('\\', '/').split('/') if x]
            norm = 'raw/' + '/'.join(parti)
            if not parti or norm in meta:
                continue
            pagini = r.get('pages')
            meta[norm] = {'pages': pagini if isinstance(pagini, int) else None,
                          'doc': r.get('doc') if isinstance(r.get('doc'), str) else None,
                          'rev': r.get('rev') if isinstance(r.get('rev'), str) else None}
    return meta


def _semnatura_manifest(vault):
    """(sig, cale reala) a manifestului din oglinda, sau (None, None) daca lipseste, iese din oglinda sau nu se poate citi."""
    cale = os.path.join(vault, *MANIFEST_RAW.split('/'))
    try:
        st = os.stat(cale)
        real = os.path.realpath(cale)
        if not real.startswith(os.path.realpath(vault) + os.sep):
            raise OSError('in afara oglinzii')
        return (st.st_mtime_ns, st.st_size), real
    except OSError:
        return None, None


_NULL_META = {'pages': None, 'doc': None, 'rev': None}


def _manifest_raw(vault):
    """Fisierele din `raw/` de pe disc, cu paginile, documentul si revizia din manifest unde exista (altfel null), ca
    [{path: 'raw/<cale>', name, ext, size, pages, doc, rev}]; intoarce (sig, existente, verificat), `sig` fiind semnatura manifestului.
    Lista vine DIN DISC (`_parcurge_raw`), cel mult o data la VERIFICARE_DISC_S; manifestul se reciteste cand i se schimba (mtime,
    marime). Un manifest lipsa sau ilizibil nu strica lista: fisierele raman, cu metadate null."""
    sig, real = _semnatura_manifest(vault)
    acum = time.monotonic()
    with _manifest_lock:
        c = _manifest_cache
        if c['vault'] != vault:
            c.update(vault=vault, sig=None, meta=None, disc=None, existente=None, verificat=0.0)
        if c['meta'] is None or sig != c['sig']:
            meta = {}
            if sig is not None:
                try:
                    meta = _citeste_manifest(real)
                except OSError:
                    sig = None
            c.update(sig=sig, meta=meta, existente=None)
        if c['disc'] is None or acum - c['verificat'] > VERIFICARE_DISC_S:
            c.update(disc=_parcurge_raw(vault), verificat=acum, existente=None)
        if c['existente'] is None:
            c['existente'] = [{**e, **c['meta'].get(e['path'], _NULL_META)} for e in c['disc']]
        return c['sig'], c['existente'], c['verificat']


def _manifest_pentru_dispozitiv(vault, exclus, sig, verificat, existente):
    """`existente` fara ce e exclus pe calea reala. Un realpath pe rand e ~64 ms la 3.000 de randuri, deci rezultatul se tine pana
    se schimba manifestul, regulile de excludere sau trece reverificarea discului (aceeasi cadenta ca `existente`)."""
    cheie = (vault, sig, verificat, exclus.reguli)
    with _manifest_lock:
        if _filtrat_cache['cheie'] == cheie:
            return _filtrat_cache['lista']
    lista = [e for e in existente if not _exclus_real(vault, exclus, e['path'])]
    with _manifest_lock:
        _filtrat_cache.update({'cheie': cheie, 'lista': lista})
    return lista


@vault_bp.route('/api/vault/raw', methods=['GET'])
@login_required
def vault_raw():
    """Continutul lui `raw/` dupa disc: `{dir, count, folders:[{name,count}], files:[{path,name,ext,size,pages,doc,rev}]}`; `pages`, `doc`,
    `rev` vin din manifest si sunt null cand manifestul nu are fisierul (sau lipseste). `dir` = subfolder relativ la raw/ (gol = radacina).
    `files` = fisierele DIRECT din `dir`; `folders` = subfolderele lui imediate, cu numarul de fisiere de sub ele (recursiv); `count` =
    toate fisierele de sub `dir` (recursiv). Dispozitivul nu vede ce e pe lista de excluderi, pe calea reala; un `dir` exclus da 403
    (inainte de 404)."""
    try:
        vault = _vault_sau_eroare()
        d = (request.args.get('dir') or '').replace('\\', '/').strip()
        if len(d) > MAX_CALE or any(ord(c) < 32 for c in d):
            raise Refuz(400, 'cale_invalida', 'dir invalid')
        parti = [p for p in d.split('/') if p]
        if parti[:1] == ['raw']:
            parti = parti[1:]
        if any(p.startswith('.') for p in parti):
            raise Refuz(403, 'cale_refuzata', 'cale refuzata')
        d = '/'.join(parti)
        dispozitiv = _este_dispozitiv()
        exclus = _filtru_exclus(vault) if dispozitiv else None
        if exclus and parti and _exclus_real(vault, exclus, 'raw/' + d):
            raise Refuz(403, 'exclus', 'folderul nu se da tokenului de dispozitiv')
        sig, existente, verificat = _manifest_raw(vault)
    except Refuz as e:
        return _refuz(e)
    prefix = 'raw/' + d + '/' if d else 'raw/'
    if exclus:
        existente = _manifest_pentru_dispozitiv(vault, exclus, sig, verificat, existente)
    intrari = [e for e in existente if e['path'].startswith(prefix)]
    if d and not intrari:
        return _eroare(404, 'nu_exista', 'folder necunoscut sau gol')
    foldere, fisiere = {}, []
    for e in intrari:
        rest = e['path'][len(prefix):]
        if '/' in rest:
            nume = rest.split('/', 1)[0]
            foldere[nume] = foldere.get(nume, 0) + 1
        else:
            fisiere.append(e)
    fisiere.sort(key=lambda e: e['name'].lower())
    raspuns = jsonify({'dir': d, 'count': len(intrari),
                       'folders': [{'name': n, 'count': foldere[n]} for n in sorted(foldere, key=str.lower)],
                       'files': fisiere})
    # ETag = manifestul (metadatele) + cine cere + folderul + fisierele de sub el cu marimea lor: 304 doar daca discul e la fel.
    amprenta = hashlib.sha256(('%s|%s|%s|' % (sig, dispozitiv, d) + '\0'.join('%s:%s' % (e['path'], e['size']) for e in intrari)
                               ).encode('utf-8')).hexdigest()[:24]
    raspuns.set_etag(amprenta)
    raspuns.headers['Cache-Control'] = 'private, no-cache'
    return raspuns.make_conditional(request)


@vault_bp.route('/api/vault/note', methods=['GET'])
@login_required
def vault_note():
    try:
        vault = _vault_sau_eroare()
        rel = request.args.get('path') or ''
        if not rel or len(rel) > MAX_CALE:
            raise Refuz(400, 'lipseste_path', 'path lipseste sau e prea lung')
    except Refuz as e:
        return _refuz(e)
    _maybe_refresh_vault(vault)
    return _nota_raspuns(vault, rel)


# --------------------------------------------------------------------------- caile fisierelor

def _normalizeaza(rel):
    """Calea ceruta, normalizata (`/`, fara componente goale), sau Refuz: `..`, componente ascunse, cai absolute, caractere de control."""
    if not isinstance(rel, str) or not rel or len(rel) > MAX_CALE or any(ord(c) < 32 for c in rel):
        raise Refuz(400, 'cale_invalida', 'cale invalida')
    rel = rel.replace('\\', '/')
    if rel.startswith('/') or re.match(r'^[A-Za-z]:', rel):
        raise Refuz(400, 'cale_invalida', 'calea trebuie sa fie relativa la vault')
    parti = [p for p in rel.split('/') if p]
    if not parti:
        raise Refuz(400, 'cale_invalida', 'cale invalida')
    if any(p.startswith('.') for p in parti):
        raise Refuz(403, 'cale_refuzata', 'cale refuzata')
    return '/'.join(parti)


def _extensie(nume):
    return posixpath.splitext(nume)[1].lower().lstrip('.')


class Fisier:
    """Un fisier de servit: calea reala, numele, extensia, tipul si, pentru un atasament, tipul lui exact."""

    def __init__(self, cale, nume, ext, tip, sursa, tip_exact=None):
        self.cale, self.nume, self.ext, self.tip, self.sursa, self.tip_exact = cale, nume, ext, tip, sursa, tip_exact


def _tip_fisier(ext):
    """Tipul servit pentru o extensiune (goala = fara extensie): cel din EXT_PERMISE, text pentru EXT_TEXT, altfel binar."""
    if ext in EXT_PERMISE:
        return EXT_PERMISE[ext]
    return TIP_TEXT if ext in EXT_TEXT else TIP_BINAR


def _rezolva_vault(vault, rel, dispozitiv):
    """Fisierul din oglinda (inclusiv de sub `raw/`) cerut ca `rel`, cu orice extensie sau fara. Ordinea: forma caii (400/403), realpath
    in oglinda sau in `realpath(oglinda/raw)` (403), componente ascunse in calea reala (403), lista de excluderi pentru dispozitiv
    (403) si abia apoi existenta (404): 403 si 404 nu arata ce fisiere exista."""
    rn = _normalizeaza(rel)
    ext = _extensie(rn)
    real = os.path.realpath(os.path.join(os.path.realpath(vault), *rn.split('/')))
    rel_real = _rel_oglinda(vault, real)
    if rel_real is None or any(p.startswith('.') for p in rel_real.split('/')):
        raise Refuz(403, 'cale_refuzata', 'cale refuzata')
    if dispozitiv:
        exclus = _filtru_exclus(vault)
        if exclus(rn) or exclus(rel_real):
            raise Refuz(403, 'exclus', 'fisierul nu se da tokenului de dispozitiv')
    if not os.path.isfile(real):
        raise Refuz(404, 'nu_exista', 'fisier necunoscut')
    return Fisier(real, posixpath.basename(rn), ext, _tip_fisier(ext), 'vault'), rn


def _rezolva_atasament(id_):
    """Atasamentul `a_<12 hex>` din firul asistentului. Acces ca la `GET /api/asistent/atasamente/<id>`: sesiune sau orice Bearer
    valid, deci si dispozitivul; nu se largeste nimic. Id-ul se potriveste STRICT inainte sa ajunga pe disc."""
    if not isinstance(id_, str) or not _RE_ATASAMENT.fullmatch(id_):
        raise Refuz(404, 'nu_exista', 'atasament necunoscut')
    gasit = _gaseste_atasament(id_)
    info = _info_dupa_cale(id_, gasit[0], gasit[1], False) if gasit is not None else None
    if info is None:
        raise Refuz(404, 'nu_exista', 'atasament necunoscut')
    cale, tip = gasit
    ext = EXTENSII_ATASAMENT[tip]
    return Fisier(cale, info['nume'], ext, tip.split(';')[0], 'asistent', tip_exact=tip), id_


# --------------------------------------------------------------------------- semnatura

def _cheie_semnare():
    """Cheie derivata din `app.secret_key` cu eticheta proprie: semnatura unui link nu se poate folosi ca semnatura de sesiune si invers."""
    k = current_app.secret_key
    k = k.encode('utf-8') if isinstance(k, str) else bytes(k)
    return hmac.new(k, b'pif-dashboard/vault-file/v1', hashlib.sha256).digest()


def _semneaza(scop, sursa, varianta, exp, cheie_fisier):
    mesaj = '\n'.join((scop, sursa, varianta, str(exp), cheie_fisier)).encode('utf-8')
    return hmac.new(_cheie_semnare(), mesaj, hashlib.sha256).hexdigest()


def _verifica_semnatura(sursa, varianta, cheie_fisier, e, s):
    """'full' sau 'device' (scope-ul celui care a cerut linkul) daca semnatura e valida si neexpirata; altfel Refuz 403.
    Sursa, varianta (`pdf`/original), calea si expirarea sunt in semnatura: schimbarea oricareia o invalideaza."""
    try:
        exp = int(e)
        s = str(s)
    except (TypeError, ValueError):
        raise Refuz(403, 'semnatura_invalida', 'semnatura invalida') from None
    gasit = None
    for scop in ('f', 'd'):
        if hmac.compare_digest(_semneaza(scop, sursa, varianta, exp, cheie_fisier).encode(), s.encode('utf-8', 'replace')):
            gasit = scop
    if gasit is None:
        raise Refuz(403, 'semnatura_invalida', 'semnatura invalida')
    acum = int(time.time())
    if exp < acum:
        raise Refuz(403, 'link_expirat', 'linkul a expirat')
    if exp - acum > VALABILITATE_LINK_S + 60:
        raise Refuz(403, 'semnatura_invalida', 'semnatura invalida')
    return 'full' if gasit == 'f' else 'device'


def _url_semnat(sursa, varianta, cheie_fisier, scop):
    exp = int(time.time()) + VALABILITATE_LINK_S
    parametri = [('e', exp), ('s', _semneaza(scop, sursa, varianta, exp, cheie_fisier))]
    if sursa != 'vault':
        parametri.append(('src', sursa))
    if varianta:
        parametri.append(('f', varianta))
    return '/vault-file/%s?%s' % (urllib.parse.quote(cheie_fisier, safe='/'), urllib.parse.urlencode(parametri)), exp


def _scop_cerere():
    """'f' (sesiune sau token de masina) sau 'd' (token de dispozitiv), pentru semnatura emisa de `/api/vault/link`."""
    return 'd' if _este_dispozitiv() else 'f'


# --------------------------------------------------------------------------- conversia Office -> PDF

TIMEOUT_CONVERSIE = 60
ASTEPTARE_CONVERSIE = 45                 # cat asteapta o cerere conversia altei cereri (un singur soffice odata)
MAX_SURSA_CONVERSIE = 50 * 1024 * 1024
MAX_CACHE = 500 * 1024 * 1024
_lock_conversie = threading.Lock()
_sha_memo = {}
_RE_SHA = re.compile(r'[0-9a-f]{64}')

try:
    import fcntl
except ImportError:                      # Windows (masina de dezvoltare): doar blocarea pe fir
    fcntl = None


def _gaseste_soffice():
    return shutil.which('soffice') or shutil.which('libreoffice')


def _sha256(cale):
    st = os.stat(cale)
    cheie = (cale, st.st_mtime_ns, st.st_size)
    if cheie in _sha_memo:
        return _sha_memo[cheie]
    h = hashlib.sha256()
    with open(cale, 'rb') as fh:
        for bucata in iter(lambda: fh.read(1024 * 1024), b''):
            h.update(bucata)
    if len(_sha_memo) > 256:
        _sha_memo.clear()
    _sha_memo[cheie] = h.hexdigest()
    return _sha_memo[cheie]


EXT_FOAIE = frozenset({'xls', 'xlsx', 'xlsm', 'ods', 'csv'})
# O foaie de calcul devine o pagina cat tabelul (fara golul paginii A4 si fara foi taiate pe mai multe pagini), ca pe telefon
# tabelul sa umple latimea. O foaie lunga (pagina mai inalta de RAPORT_FOAIE_MAX ori decat lata) se reface pe pagini obisnuite:
# 5000 de randuri ar iesi o fasie de 90 x 12800 pt, neclara in pdf.js. Numele din cache poarta `-foaie`, ca PDF-urile vechi
# (pe A4) sa nu mai fie servite.
FILTRU_FOAIE = 'pdf:calc_pdf_Export:{"SinglePageSheets":{"type":"boolean","value":"true"}}'
RAPORT_FOAIE_MAX = 4
# Un document Office pe care LibreOffice nu-l poate exporta direct se reia o data prin formatul lui ODF: intai `--convert-to ods`
# (odt, odp), apoi PDF-ul din fisierul ODF, cu acelasi filtru. LibreOffice 24.2.7 (Ubuntu 24.04, serverul) moare cu SIGABRT la
# exportul PDF al unei foi Excel cu formatare conditionata `K4=TRUE` pe celule bifa (TRUE/FALSE); acelasi document trecut prin
# .ods se exporta (Montaj_GSM3_26_230.xlsx, 2026-12-06). Formatele ODF si csv n-au alta ruta.
RUTA_ODF = {'doc': 'odt', 'docx': 'odt', 'rtf': 'odt', 'xls': 'ods', 'xlsx': 'ods', 'xlsm': 'ods', 'ppt': 'odp', 'pptx': 'odp'}
_RE_MEDIABOX =re.compile(rb'/MediaBox\s*\[\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s*\]')


# Fonturile serverului intra in PDF. Cand se schimba, PDF-urile vechi nu se mai servesc: numele din cache poarta generatia lor.
# 2 (2026-12-06): Selawik in locul lui Segoe UI (kitul office-convert.sh). Cu Noto Sans, mai lat, antetul PV-urilor Electroglobal
# isi rupea randurile in caseta de text cu inaltime fixa si pierdea IBAN-urile si numarul de la Registrul Comertului.
GENERATIE_FONTURI = 2


def _nume_cache(sha, ext):
    return '%s-g%d-%s%s.pdf' % (sha, GENERATIE_FONTURI, ext, '-foaie' if ext in EXT_FOAIE else '')


def _pagina_prea_lunga(cale):
    """True daca o pagina din PDF are inaltimea peste RAPORT_FOAIE_MAX x latimea (dupa `/MediaBox`; `/UserUnit` scaleaza ambele laturi,
    deci raportul ramane). Un PDF fara `/MediaBox` citibil (fluxuri de obiecte comprimate) trece drept bun."""
    try:
        with open(cale, 'rb') as fh:
            date = fh.read(64 * 1024 * 1024)
    except OSError:
        return False
    for m in _RE_MEDIABOX.finditer(date):
        try:
            x0, y0, x1, y1 = (float(v) for v in m.groups())
        except ValueError:
            continue
        latime, inaltime = abs(x1 - x0), abs(y1 - y0)
        if latime > 0 and inaltime / latime > RAPORT_FOAIE_MAX:
            return True
    return False


MARJA_TIMEOUT = 5                          # secunde: `timeout` din comanda opreste primul, cel din Python e plasa
MEMORIE_MAX = '600M'                       # masurat pe server: un document mic atinge ~220 MB; cu 100M OOM-ul taia abia dupa ~90 s


def _runtime_dir():
    """`XDG_RUNTIME_DIR` al utilizatorului serviciului: gunicorn nu-l are, iar fara el `systemd-run --user` cade cu
    „Failed to connect to bus". None unde nu exista (Windows, un utilizator fara sesiune systemd)."""
    if not hasattr(os, 'getuid'):
        return None
    cale = os.environ.get('XDG_RUNTIME_DIR') or '/run/user/%d' % os.getuid()
    return cale if os.path.isdir(cale) else None


def _ambalaj_disponibil():
    """(systemd-run, timeout) de pe masina; fiecare None daca lipseste. `systemd-run` numai cu un runtime dir care exista."""
    sd = shutil.which('systemd-run') if _runtime_dir() else None
    return sd, shutil.which('timeout')


def _comanda_soffice(soffice, profil_uri, outdir, intrare, systemd_run=None, timeout_bin=None, filtru='pdf'):
    """Comanda de conversie. Cu `systemd-run`: `systemd-run --user --scope --quiet -p MemoryMax=600M -p MemorySwapMax=0
    timeout 60 soffice ...` (un document care o ia razna nu mananca memoria serverului); fara el: `timeout 60 soffice ...`,
    iar fara `timeout`, soffice singur (timeout-ul Python il omoara oricum)."""
    cmd = [soffice, '-env:UserInstallation=' + profil_uri, '--headless', '--norestore', '--nolockcheck', '--nologo',
           '--nodefault', '--convert-to', filtru, '--outdir', outdir, intrare]
    if timeout_bin:
        cmd = [timeout_bin, str(TIMEOUT_CONVERSIE)] + cmd
    if systemd_run:
        cmd = [systemd_run, '--user', '--scope', '--quiet', '-p', 'MemoryMax=' + MEMORIE_MAX, '-p', 'MemorySwapMax=0'] + cmd
    return cmd


def _executa_soffice(cmd, cwd, env, timeout):
    """Ruleaza soffice si intoarce (cod, stderr). La timeout omoara tot grupul de procese (`soffice` e un script care porneste
    `soffice.bin`); TimeoutExpired se ridica. Locul in care testele inlocuiesc subprocesul."""
    posix = os.name == 'posix'
    p = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, start_new_session=posix)
    try:
        _o, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            if posix:
                os.killpg(p.pid, 9)
            else:
                p.kill()
        except OSError:
            pass
        p.communicate()
        raise
    return p.returncode, (err or b'').decode('utf-8', 'replace')


class _BlocareConversie:
    """Un singur soffice odata, intre fire (lock) si intre workeri (flock pe `.conv.lock`): profilul LibreOffice nu e
    folosibil de doua procese deodata."""

    def __init__(self):
        self._fd = None
        self._tinut = False

    def __enter__(self):
        limita = time.monotonic() + ASTEPTARE_CONVERSIE
        ocupat = Refuz(503, 'conversie_ocupata', 'Se converteste alt document, reincearca in cateva secunde')
        if not _lock_conversie.acquire(timeout=ASTEPTARE_CONVERSIE):
            raise ocupat
        self._tinut = True
        try:
            if fcntl is not None:
                os.makedirs(DIR_CACHE, exist_ok=True)
                self._fd = os.open(os.path.join(DIR_CACHE, '.conv.lock'), os.O_CREAT | os.O_RDWR, 0o600)
                while True:
                    try:
                        fcntl.flock(self._fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except OSError:
                        if time.monotonic() > limita:
                            raise ocupat from None
                        time.sleep(0.2)
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *_):
        if self._fd is not None:
            os.close(self._fd)                  # inchiderea elibereaza si flock-ul
            self._fd = None
        if self._tinut:
            self._tinut = False
            _lock_conversie.release()


TTL_ESEC_S = 300                         # cat tine un document care n-a putut fi convertit: 502 pe loc, fara soffice si fara lock


def _marcaj_esec(sha, ext):
    return os.path.join(DIR_CACHE, '%s-%s.fail' % (sha, ext))


def _esec_proaspat(sha, ext):
    """True daca aceeasi continut (sha256 + extensie) a esuat in ultimele TTL_ESEC_S secunde. Fara el, un .docx stricat ar relansa soffice
    la fiecare cerere, iar fiecare esec ar tine lock-ul pana la 60 s, pe o ruta fara limita de cereri."""
    try:
        return time.time() - os.path.getmtime(_marcaj_esec(sha, ext)) < TTL_ESEC_S
    except OSError:
        return False


def _noteaza_esec(sha, ext):
    try:
        os.makedirs(DIR_CACHE, exist_ok=True)
        with open(_marcaj_esec(sha, ext), 'w') as fh:
            fh.write(str(int(time.time())))
    except OSError:
        logger.warning('vault: marcajul de esec nu s-a putut scrie')


def _taie_cache():
    """Tine cache-ul sub MAX_CACHE (sterge cele mai vechi PDF-uri convertite, reconvertibile) si scoate marcajele de esec expirate."""
    try:
        intrari = [p for p in os.scandir(DIR_CACHE) if p.is_file()]
    except OSError:
        return
    acum = time.time()
    fisiere = []
    for p in intrari:
        try:
            st = p.stat()
        except OSError:
            continue
        if p.name.endswith('.fail'):
            if acum - st.st_mtime >= TTL_ESEC_S:
                try:
                    os.remove(p.path)
                except OSError:
                    pass
        elif p.name.endswith('.pdf'):
            fisiere.append((st, p.path))
    total = sum(st.st_size for st, _p in fisiere)
    for st, cale in sorted(fisiere, key=lambda x: x[0].st_mtime):
        if total <= MAX_CACHE:
            break
        try:
            os.remove(cale)
            total -= st.st_size
        except OSError:
            pass


def _sha256_fisier(cale):
    h = hashlib.sha256()
    with open(cale, 'rb') as fh:
        for bucata in iter(lambda: fh.read(1024 * 1024), b''):
            h.update(bucata)
    return h.hexdigest()


def _ruleaza_conversie(soffice, profil_uri, lucru, intrare, env, systemd_run, timeout_bin, filtru='pdf'):
    """(cod, stderr) al conversiei; Refuz 504 la timeout, 502 daca nu porneste. Daca `systemd-run` insusi nu poate porni scope-ul
    (fara bus), reia o data direct, fara el."""
    for sd in ((systemd_run, None) if systemd_run else (None,)):
        cmd = _comanda_soffice(soffice, profil_uri, lucru, intrare, sd, timeout_bin, filtru)
        try:
            cod, err = _executa_soffice(cmd, lucru, env, TIMEOUT_CONVERSIE + MARJA_TIMEOUT)
        except subprocess.TimeoutExpired:
            raise Refuz(504, 'conversie_timeout', 'conversia a depasit %d s' % TIMEOUT_CONVERSIE) from None
        except OSError:
            logger.exception('vault: soffice nu a pornit')
            raise Refuz(502, 'conversie_nu_porneste', 'conversia nu a putut porni') from None
        if cod == 124:                                       # `timeout` a oprit-o
            raise Refuz(504, 'conversie_timeout', 'conversia a depasit %d s' % TIMEOUT_CONVERSIE)
        if sd and cod != 0 and ('Failed to connect' in err or 'Failed to start' in err):
            logger.warning('vault: systemd-run nu a pornit scope-ul (%s); conversia ruleaza direct', err.strip()[-120:])
            continue
        return cod, err
    return cod, err


def _pdf_scris(cod, iesire):
    """Conversia a reusit: cod 0 si un fisier nevid care incepe cu `%PDF-`."""
    if cod != 0 or not os.path.isfile(iesire) or os.path.getsize(iesire) == 0:
        return False
    with open(iesire, 'rb') as fh:
        return fh.read(5) == b'%PDF-'


def _pdf_convertit(fisier):
    """Calea PDF-ului convertit din `fisier` (cache pe sha256). Refuz: 501 fara soffice, 413 sursa prea mare, 504 timeout,
    502 conversie esuata (si 502 pe loc, 5 minute, pentru acelasi continut care tocmai a esuat), 503 ocupat.

    Ordinea conteaza: sha256 pe sursa doar pentru calea rapida (cache, marcaj de esec); la conversie se copiaza SURSA in directorul de
    lucru, se calculeaza sha256 pe COPIE si pe el se alege destinatia: un fisier rescris intre hash si copiere (git reset --hard)
    nu mai ajunge in cache sub hash-ul continutului vechi."""
    soffice = _gaseste_soffice()
    if not soffice:
        raise Refuz(501, 'conversie_indisponibila', 'conversia Office nu e instalata pe server (originalul se poate descarca)')
    try:
        if os.path.getsize(fisier.cale) > MAX_SURSA_CONVERSIE:
            raise Refuz(413, 'prea_mare', 'documentul e prea mare pentru conversie (maxim %d MB)' % (MAX_SURSA_CONVERSIE // 1024 // 1024))
        sha = _sha256(fisier.cale)
    except OSError:
        raise Refuz(404, 'nu_exista', 'fisier necunoscut') from None
    refuz_esec = Refuz(502, 'conversie_esuata', 'documentul nu s-a putut converti (incercat acum cateva minute); originalul se poate descarca')
    destinatie = os.path.join(DIR_CACHE, _nume_cache(sha, fisier.ext))
    if os.path.isfile(destinatie):
        return destinatie
    if _esec_proaspat(sha, fisier.ext):
        raise refuz_esec
    with _BlocareConversie():
        os.makedirs(DIR_CACHE, exist_ok=True)
        lucru = tempfile.mkdtemp(prefix='.conv-', dir=DIR_CACHE)
        sha_conv = sha
        try:
            intrare = os.path.join(lucru, 'in.' + fisier.ext)           # nume fix: fara caractere ciudate din numele original
            try:
                shutil.copyfile(fisier.cale, intrare)
                sha_conv = _sha256_fisier(intrare)
            except OSError:
                raise Refuz(404, 'nu_exista', 'fisier necunoscut') from None
            destinatie = os.path.join(DIR_CACHE, _nume_cache(sha_conv, fisier.ext))
            if os.path.isfile(destinatie):                              # a facut-o cererea dinaintea noastra (sau continutul s-a schimbat)
                return destinatie
            if _esec_proaspat(sha_conv, fisier.ext):
                raise refuz_esec
            profil = os.path.join(DIR_CACHE, 'lo-profil')
            casa = os.path.join(DIR_CACHE, 'lo-acasa')
            os.makedirs(profil, exist_ok=True)
            os.makedirs(casa, exist_ok=True)
            profil_uri = Path(profil).resolve().as_uri()
            env = _env_minim()
            env['HOME'] = casa
            runtime = _runtime_dir()
            if runtime:
                env['XDG_RUNTIME_DIR'] = runtime
            sd, timeout_bin = _ambalaj_disponibil()
            try:
                iesire = os.path.join(lucru, 'in.pdf')
                filtru = FILTRU_FOAIE if fisier.ext in EXT_FOAIE else 'pdf'

                def in_pdf(sursa):
                    cod, err = _ruleaza_conversie(soffice, profil_uri, lucru, sursa, env, sd, timeout_bin, filtru)
                    ok = _pdf_scris(cod, iesire)
                    if ok and filtru != 'pdf' and _pagina_prea_lunga(iesire):
                        os.remove(iesire)                    # foaie lunga: pe pagini obisnuite
                        cod, err = _ruleaza_conversie(soffice, profil_uri, lucru, sursa, env, sd, timeout_bin, 'pdf')
                        ok = _pdf_scris(cod, iesire)
                    return ok, cod, err

                ok, cod, err = in_pdf(intrare)
                odf = RUTA_ODF.get(fisier.ext)
                if not ok and odf:
                    logger.warning('vault: exportul direct a esuat (cod %s): %s; reiau prin .%s', cod, err.strip()[-200:], odf)
                    if os.path.exists(iesire):
                        os.remove(iesire)
                    cod, err = _ruleaza_conversie(soffice, profil_uri, lucru, intrare, env, sd, timeout_bin, odf)
                    intrare_odf = os.path.join(lucru, 'in.' + odf)
                    if cod == 0 and os.path.isfile(intrare_odf) and os.path.getsize(intrare_odf) > 0:
                        ok, cod, err = in_pdf(intrare_odf)
                if not ok:
                    logger.warning('vault: conversia a esuat (cod %s): %s', cod, err.strip()[-200:])
                    raise Refuz(502, 'conversie_esuata', 'conversia documentului a esuat')
            except Refuz as e:
                if e.status in (502, 504) and e.code != 'conversie_nu_porneste':   # esec al documentului; nu 503 (ocupat), 501 sau un soffice care nu porneste
                    _noteaza_esec(sha_conv, fisier.ext)
                raise
            os.replace(iesire, destinatie)                   # atomic: cache-ul nu are niciodata un PDF pe jumatate
        finally:
            shutil.rmtree(lucru, ignore_errors=True)
    _taie_cache()
    return destinatie


# --------------------------------------------------------------------------- link si fisier

def _este_office(ext):
    return ext in EXT_OFFICE


@vault_bp.route('/api/vault/link', methods=['GET'])
@login_required
def vault_link():
    """URL semnat, valabil 2 ore, pentru un fisier. `?path=` (oglinda, inclusiv `raw/`) sau `?src=asistent&id=a_...`.
    Raspuns: {url, original_url, expires, name, ext, src, converted, conversion_available}. `url` e ce deschide viewerul: pentru un
    document Office e PDF-ul convertit (la prima cerere, cu LibreOffice), pentru restul chiar fisierul; `original_url` e fisierul
    nemodificat (pentru „Open with...”)."""
    sursa = request.args.get('src') or 'vault'
    try:
        if sursa not in SURSE:
            raise Refuz(400, 'src_invalid', 'src: vault sau asistent')
        if sursa == 'vault':
            vault = _vault_sau_eroare()
            rel = request.args.get('path') or ''
            if not rel:
                raise Refuz(400, 'lipseste_path', 'path lipseste')
            fisier, cheie = _rezolva_vault(vault, rel, _este_dispozitiv())
        else:
            fisier, cheie = _rezolva_atasament(request.args.get('id') or '')
    except Refuz as e:
        return _refuz(e)
    scop = _scop_cerere()
    url_original, exp = _url_semnat(sursa, '', cheie, scop)
    office = _este_office(fisier.ext)
    url = _url_semnat(sursa, 'pdf', cheie, scop)[0] if office else url_original
    return jsonify({'url': url, 'original_url': url_original, 'expires': exp, 'name': fisier.nume, 'ext': fisier.ext,
                    'src': sursa, 'converted': office, 'conversion_available': bool(office and _gaseste_soffice())})


def _autentifica(sursa, varianta, cheie_fisier):
    """Scope-ul cererii de fisier: 'full' sau 'device'. Semnatura (daca e prezenta), apoi sesiunea, apoi Bearer."""
    if 'e' in request.args or 's' in request.args:
        return _verifica_semnatura(sursa, varianta, cheie_fisier, request.args.get('e'), request.args.get('s'))
    if 'authenticated' in session:
        return 'full'
    scop = scope_token_cerere()
    if scop is None:
        raise Refuz(401, 'neautorizat', 'Unauthorized')
    return scop


def _trimite(fisier, cale, tip, nume, ca_atasament, tip_antet=None):
    r = send_file(cale, mimetype=tip.split(';')[0], conditional=True, etag=True, max_age=None)
    if tip_antet or ';' in tip:                  # werkzeug adauga singur `charset` la text/*: tipul complet se pune dupa, o singura data
        r.headers['Content-Type'] = tip_antet or tip
    r.headers['Cache-Control'] = CACHE_FISIER
    r.headers['X-Content-Type-Options'] = 'nosniff'
    r.headers['Content-Disposition'] = "%s; filename*=UTF-8''%s" % ('attachment' if ca_atasament else 'inline',
                                                                   urllib.parse.quote(nume, safe=''))
    if fisier.ext == 'svg' or (fisier.ext not in EXT_DIRECTE and not _este_office(fisier.ext)):
        r.headers['Content-Security-Policy'] = 'sandbox'          # text, binar, atasament text: nimic nu se randeaza pe originea serverului
    return r


@vault_bp.route('/vault-file/<path:rel>', methods=['GET'])
def vault_file(rel):
    """Fisierul. In afara `/api/`: fara limita de cereri (pdf.js trimite multe cereri Range). Fara gzip: `send_file(conditional=True)`
    raspunde 206 cu `Content-Range` exact. `?src=asistent` = atasament (id in loc de cale); `?f=pdf` = PDF-ul convertit al unui Office."""
    sursa = request.args.get('src') or 'vault'
    varianta = request.args.get('f') or ''
    try:
        if sursa not in SURSE or varianta not in ('', 'pdf'):
            raise Refuz(400, 'parametru_invalid', 'src sau f invalid')
        cheie, cale_rea = rel, None
        if sursa == 'vault':
            try:
                cheie = _normalizeaza(rel)
            except Refuz as e:
                cale_rea = e                       # intai autentificarea: cine nu e autentificat primeste 401, nu 403/400
        scop = _autentifica(sursa, varianta, cheie)
        if cale_rea is not None:
            raise cale_rea
        if sursa == 'vault':
            fisier, _ = _rezolva_vault(_vault_sau_eroare(), rel, scop == 'device')
        else:
            fisier, _ = _rezolva_atasament(rel)
        if varianta == 'pdf':
            if not _este_office(fisier.ext):
                raise Refuz(400, 'nu_se_converteste', 'doar documentele Office se convertesc in PDF')
            pdf = _pdf_convertit(fisier)
    except Refuz as e:
        extra = {'Retry-After': 10} if e.status == 503 else {}
        return _eroare(e.status, e.code, e.mesaj, **extra)
    if varianta == 'pdf':
        stem = posixpath.splitext(fisier.nume)[0] or 'document'
        return _trimite(fisier, pdf, 'application/pdf', stem + '.pdf', False)
    return _trimite(fisier, fisier.cale, fisier.tip, fisier.nume, _este_office(fisier.ext) or fisier.tip == TIP_BINAR, fisier.tip_exact)


# --------------------------------------------------------------------------- viewerul pdf.js

TIPURI_PDFJS = {'.ftl': 'text/plain', '.bcmap': 'application/octet-stream', '.icc': 'application/octet-stream',
                '.pfb': 'application/octet-stream'}


def _static_vendor(baza, rel, csp=None, cache=CACHE_PDFJS, cu_cors=False):
    """Un fisier din `vendor/<biblioteca>/`: public (cod static fara date), cu `safe_join` si verificarea realpath-ului (o legatura simbolica
    nu iese din folder), tipul din `TIPURI`/`TIPURI_PDFJS` (cu `nosniff`, un tip gresit nu se executa) si ETag (conditional). `cu_cors`:
    originile aplicatiei Android (`cors.ORIGINI`) primesc `Access-Control-Allow-Origin`, fiindca fonturile dintr-un stylesheet de pe alta
    origine se incarca in mod CORS; `Vary: Origin` ca un cache sa nu dea raspunsul unei origini alteia."""
    cale = safe_join(baza, rel)
    if cale is None or not os.path.isfile(cale):
        r = jsonify({'error': 'Not found', 'code': 'nu_exista'})
        r.status_code = 404
    else:
        real_baza = os.path.realpath(baza)
        if os.path.commonpath([real_baza, os.path.realpath(cale)]) != real_baza:
            r = jsonify({'error': 'Not found', 'code': 'nu_exista'})
            r.status_code = 404
        else:
            ext = os.path.splitext(cale)[1].lower()
            tip = TIPURI_PDFJS.get(ext) or TIPURI.get(ext, TIP_IMPLICIT)
            r = send_file(cale, mimetype=tip, conditional=True, etag=True, max_age=None)
            r.headers['Cache-Control'] = cache
            r.headers['X-Content-Type-Options'] = 'nosniff'
            if csp:
                r.headers['Content-Security-Policy'] = csp
    if cu_cors:
        r.vary.add('Origin')
        origine = request.headers.get('Origin')
        if origine in ORIGINI:
            r.headers['Access-Control-Allow-Origin'] = origine
    return r


def _viewer_html():
    """`web/viewer.html` cu puntea versionata: `"torqa-bridge.js"` devine `"torqa-bridge.js?v=<12 hex>"` (la fel CSS-ul), versiunea
    fiind din continutul celor doua fisiere. Se reface doar cand se schimba mtime-ul unuia din cele trei fisiere."""
    web = os.path.join(DIR_PDFJS, 'web')
    cai = [os.path.join(web, 'viewer.html')] + [os.path.join(web, nume) for nume in PUNTEA_PDFJS]
    cheie = tuple(os.stat(c).st_mtime_ns for c in cai)
    if _viewer_versionat['cheie'] != cheie:
        h = hashlib.sha256()
        for cale in cai[1:]:
            with open(cale, 'rb') as fh:
                h.update(fh.read())
        versiune = h.hexdigest()[:12]
        with open(cai[0], encoding='utf-8') as fh:
            html = fh.read()
        for nume in PUNTEA_PDFJS:
            html = html.replace(f'"{nume}"', f'"{nume}?v={versiune}"')
        corp = html.encode('utf-8')
        _viewer_versionat.update(cheie=cheie, corp=corp, etag=hashlib.sha256(corp).hexdigest()[:20])
    return _viewer_versionat['corp'], _viewer_versionat['etag']


@vault_bp.route('/pdfjs/<path:rel>', methods=['GET'])
def pdfjs(rel):
    """Viewerul pdf.js vendorizat (`vendor/pdfjs/`, vezi README-ul de acolo): cod static fara date, deci public. Politica lui e
    in `CSP_PDFJS`. Fara `X-Frame-Options`: ar bloca iframe-ul cross-origin din aplicatia Android, iar `frame-ancestors` fixeaza deja parintii
    (app.py nu pune `DENY` pe `/pdfjs/`). `web/viewer.html` vine din `_viewer_html` (puntea versionata), cu `no-cache`."""
    if rel == 'web/viewer.html':
        corp, etag = _viewer_html()
        r = current_app.response_class(corp, mimetype='text/html')
        r.set_etag(etag)
        r.make_conditional(request)
        r.headers['Cache-Control'] = CACHE_VIEWER
        r.headers['X-Content-Type-Options'] = 'nosniff'
        r.headers['Content-Security-Policy'] = CSP_PDFJS
        return r
    return _static_vendor(DIR_PDFJS, rel, csp=CSP_PDFJS)


# --------------------------------------------------------------------------- KaTeX si Mermaid (incarcate de cititor la nevoie)

@vault_bp.route('/katex/<path:rel>', methods=['GET'])
def katex(rel):
    """KaTeX vendorizat (`vendor/katex/`, vezi README-ul de acolo): `katex.min.js|css`, `contrib/auto-render.min.js`, `fonts/*.woff2`.
    Public, ca `/pdfjs/`; Torqa il incarca din server fiindca nu poate lua dependinte noi in radacina."""
    return _static_vendor(DIR_KATEX, rel, cache=CACHE_BIBLIOTECI, cu_cors=True)


@vault_bp.route('/mermaid/<path:rel>', methods=['GET'])
def mermaid(rel):
    """Mermaid vendorizat (`vendor/mermaid/mermaid.min.js`, vezi README-ul de acolo; seteaza `globalThis.mermaid`). Public, ca `/katex/`."""
    return _static_vendor(DIR_MERMAID, rel, cache=CACHE_BIBLIOTECI, cu_cors=True)
