# Cititorul de vault din Torqa: arborele notelor, o nota, cautarea, termenii din manuale si ORICE fisier al vault-ului
# (PDF-uri din `raw/`, imagini, documente Office, texte, arhive, atasamentele din firul asistentului), ca in Obsidian.
#
# Sursa e oglinda git a vault-ului Knowledge de pe server (`~/Projects/Knowledge`, `obsidian_vault_path`; vezi
# `blueprints/obsidian.py`). `raw/` din oglinda e o LEGATURA spre folderul Insync (18 GB de manuale): realpath-ul unui fisier
# de acolo iese din radacina oglinzii, deci o cale e buna daca realpath-ul ei sta in radacina SAU in `realpath(oglinda/raw)`.
#
# Rute (GET, afara de `PUT /api/vault/recent`; scope-ul fiecareia in `docs/decizii/2026-12-05-cititor-vault.md` si in SCHEMA_REFERENCE.md):
#   /api/vault/tree               fisierele .md urmarite de git, {path, title, size, mtime} (`notes`), plus `files` (orice alt fisier
#                                 urmarit de git, cu orice extensie sau fara, fara componente ascunse); cache pe commit-ul HEAD
#   /api/vault/raw?dir=           raw/ dupa DISC: foldere cu numar de fisiere si fisiere cu size de pe disc; manifestul
#                                 (references/data/raw-manifest.jsonl) doar adauga pagini, doc, rev (null daca lipsesc)
#   /api/vault/note?path=         o nota: {path, title, content, mtime, rev, editable} (`rev` = sha256 al octetilor fisierului)
#   PUT /api/vault/note           {path, content, base}: salveaza o nota .md din wiki/, notes/ sau inbox/ (commit + push in Knowledge); doar
#                                 sesiunea si tokenul de masina, NICIODATA dispozitivul; 409 cu continutul curent cand `base` nu mai e `rev`-ul de acum
#   POST /api/vault/nota-teren    {path, text, day, time}: adauga `**HH:MM** text` sub antetul zilei in `wiki/job/projects/<client>/<slug>/notes.md` (care exista);
#                                 singura scriere in note a dispozitivului (`DEVICE_TOKEN_WRITE_EXCEPTIONS`); 201 {path, rev}; 60 pe ora pe identitate
#   /api/vault/backlinks?path=   {path, links: [{path, title}]}: notele care leaga spre o nota (`[x](cale.md#ancora)` si `[[nota]]`/`[[nota|text]]`,
#                                 rezolvate ca in Torqa; `blueprints/vault_legaturi.py`), unice, dupa cale, cel mult 50; indexul se tine pe HEAD
#   /api/vault/search?q&kind&n    `tools/vaultq.py` din oglinda, parsat
#   /api/vault/term?q&family&n    `tools/kb.py find --json` din oglinda: claims, noduri de cuprins, pagini din manuale
#   /api/vault/find?q&project&kinds&n  o singura cautare: note + coduri (vaultq) si manuale (lista `raw/` + manifestul: titlu, familie, editie, pagini),
#                                 cu ordonare dupa proiectul curent (`project` = README-ul lui sau `dashboard_id`); `/search` ramane neschimbata
#   /api/vault/link?path=         URL semnat (2 ore) pentru un fisier din oglinda; `?src=asistent&id=a_...` pentru un atasament
#   /api/vault/home               {commit, projects, families, changes, changes_available}: toate dosarele de proiect, familiile de
#                                 echipament (note, proiecte, manuale) si „nou in vault” (git-ul oglinzii, 30 de zile); cache pe HEAD
#   /api/vault/family?family=     o familie: notele pe rol, proiectele ei, manualele din raw/manuale/<familie>/ (sau raw/<familie>/), cele doua tabele generate
#   /api/vault/code?family&q      randurile unui cod din fault-codes.md / parameters.md (cu linia din fisier) + unde mai apare codul
#                                 in wiki/job; tabelele se parseaza o data pe commit HEAD, nu la fiecare cerere
#   /api/vault/codes?family&doc&cat&offset&limit  indexul unui tabel generat, pe pagini (50, cel mult 100) si pe sectiuni H2: randuri usoare
#                                 (cod, nume, coloanele scurte, linia din fisier), in ordinea fisierului; acelasi cache pe HEAD ca `/code`
#   /api/vault/recent             GET/PUT: lista „Recent” a cititorului, tinuta pe server (`app_settings`, cheia `vault_recent`);
#                                 PUT uneste lista primita cu cea tinuta; singura scriere pe care dispozitivul o are sub /api/vault/
#   /vault-file/<cale>            fisierul (orice extensiune), cu Range (206); in afara lui /api/, deci fara limita de cereri
#   /pdfjs/<cale>                 viewerul pdf.js vendorizat (`vendor/pdfjs/`), cod static, public
#   /katex/<cale>, /mermaid/<cale>  KaTeX si Mermaid vendorizate (`vendor/katex/`, `vendor/mermaid/`), publice, cu CORS pentru originile din cors.py
#
# Acces: login_required (sesiune sau Bearer) pe /api/vault/*. Sesiunea si tokenul de masina vad tot; tokenul de dispozitiv
# nu vede ce e pe lista de excluderi (`_exclus`, obsidian.py), la TOATE rutele, pe calea reala si inainte de `isfile`.
# Dispozitivul doar citeste (`utils.DEVICE_TOKEN_READ_ONLY_PREFIX`), in afara de `PUT /api/vault/recent` (`DEVICE_TOKEN_WRITE_EXCEPTIONS`); un telefon pierdut
# nu rescrie note (`PUT /api/vault/note` da 401 dispozitivului, nu exista exceptie; `POST /api/vault/nota-teren` doar adauga o linie). `/vault-file/` accepta, in ordinea asta: o semnatura valida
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
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import urllib.parse
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import Blueprint, current_app, jsonify, request, send_file, session
from werkzeug.security import safe_join

from blueprints.asistent import (
    EXTENSII_ATASAMENT, _RE_ATASAMENT, _gaseste_atasament, _info_dupa_cale,
)
from blueprints import obsidian, vault_legaturi, vault_nota_teren
from blueprints.obsidian import (
    DEFAULT_VAULT_BRANCH, FAMILII_FILE, MAX_NOTA_EDITARE, VAULT_COMMIT_AUTHOR, _filtru_exclus, _git_env, _maybe_refresh_vault,
    _nota_raspuns, _obsidian_safe_path, _obsidian_vault, _este_dispozitiv, _rel_oglinda, blocare_vault, motiv_needitabila, text_nota,
)
from blueprints.torqa_web import TIPURI, TIP_IMPLICIT
from cors import ORIGINI
from database import get_db
from ratelimit import LimitaIncercari, cale_implicita
from utils import UPLOAD_FOLDER, get_app_setting, login_required, scope_token_cerere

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


def _cauta_vaultq(vault, q, kind, cerute, maxim, exclus):
    """`tools/vaultq.py` din oglinda, parsat si curatat: [{path, line, title, snippet, zone}] (cel mult `maxim`), fara cai care ies din vault si, pentru
    dispozitiv (`exclus`), fara ce e exclus pe calea reala. `cerute` = cate rezultate cere scriptul (inainte de filtre). Refuz 502/503/504 la esec."""
    # `--` inaintea interogarii: un q care incepe cu `-` (`--build`) nu e luat drept optiune.
    argv = ['tools/vaultq.py', '-n', str(cerute)] + (['--kind', kind] if kind else []) + ['--', q]
    cod, out, err = _ruleaza_script(vault, argv)
    if cod not in (0, 1):
        logger.warning('vault: vaultq a iesit cu %s: %s', cod, err.strip()[-200:])
        raise Refuz(502, 'cautare_esuata', 'vaultq a esuat')
    rezultate = []
    for h in _parseaza_vaultq(out):
        cale = _cale_din_rezultat(h['path'])
        if cale is None or (exclus and _exclus_real(vault, exclus, cale)):
            continue
        rezultate.append({'path': cale, 'line': h['line'], 'title': h['title'], 'snippet': h.get('snippet', ''), 'zone': h['zone']})
        if len(rezultate) >= maxim:
            break
    return rezultate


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
        exclus = _filtru_exclus(vault) if _este_dispozitiv() else None
        rezultate = _cauta_vaultq(vault, q, kind, min(n * 3, 75), n, exclus)
    except Refuz as e:
        return _refuz(e)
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
    if not intrari and len(parti) == 1 and RE_FAMILIE.match(d):
        # o familie ceruta cu numele ei de dinainte de mutare (`dir=<familie>`, cum o cere pagina de familie a unui Torqa mai vechi)
        d = '%s/%s' % (DIR_MANUALE, d)
        prefix = 'raw/' + d + '/'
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
    return _nota_raspuns(vault, rel, _editabila, _capacitati_nota)


# --------------------------------------------------------------------------- note care leaga spre o nota (GET /api/vault/backlinks)

MAX_BACKLINKS = 50
_leg_lock = threading.Lock()
# `parsate`: calea sursei -> (mtime, size, hrefuri markdown deja rezolvate, tinte `[[...]]` nerezolvate); ce s-a citit din fisier se
# pastreaza peste commit-uri cat nota are aceeasi data si marime. `inverse`: 'f' (sesiune, masina) / 'd' (dispozitiv) -> (cheie, {tinta: {surse}}),
# refacut cand se schimba HEAD sau lista de excluderi; rezolvarea `[[...]]` depinde de TOATE notele, deci nu se tine pe fisier.
_leg_cache = {'vault': None, 'parsate': {}, 'inverse': {}}


def _citeste_legaturile(vault, rel):
    """(hrefuri rezolvate, tinte `[[...]]`) din nota `rel`, sau None daca nu se poate citi. Textul vine ca la `GET /api/vault/note`."""
    try:
        with open(os.path.join(vault, *rel.split('/')), 'rb') as fh:
            octeti = fh.read(MAX_NOTA_CORP)
    except OSError:
        return None
    hrefuri, tinte = vault_legaturi.extrage(text_nota(octeti))
    rezolvate = {vault_legaturi.rezolva_href(rel, h) for h in hrefuri}
    return tuple(sorted(c for c in rezolvate if c and c.lower().endswith('.md'))), tinte


def _inversul_legaturilor(vault, commit, note, exclus):
    """{nota tinta: {notele care leaga spre ea}} pentru scope-ul cererii (`exclus` = filtrul dispozitivului, None = tot vault-ul). Surse = notele
    din arbore (pe dispozitiv, fara cele excluse); `[[...]]` se rezolva pe aceleasi note, ca in aplicatie. Fara autolegaturi."""
    scop = 'd' if exclus else 'f'
    cheie = (commit, exclus.reguli if exclus else None)
    with _leg_lock:
        c = _leg_cache
        if c['vault'] != vault:
            c.update(vault=vault, parsate={}, inverse={})
        gata = c['inverse'].get(scop)
        if gata and gata[0] == cheie:
            return gata[1]
        surse = [n for n in note if not exclus(n['path'])] if exclus else note
        parsate, noi = c['parsate'], {}
        for n in surse:
            v = parsate.get(n['path'])
            if v and v[0] == n['mtime'] and v[1] == n['size']:
                noi[n['path']] = v
                continue
            legaturi = _citeste_legaturile(vault, n['path'])
            if legaturi is not None:
                noi[n['path']] = (n['mtime'], n['size']) + legaturi
        parsate.update(noi)
        in_arbore = {n['path'] for n in note}
        for k in [k for k in parsate if k not in in_arbore]:          # o nota care a iesit din arbore iese si din cache
            del parsate[k]
        rez = vault_legaturi.Rezolvator(surse)
        inverse = {}
        for cale, v in noi.items():
            tinte = set(v[2])
            tinte.update(rez.rezolva(t, cale) for t in v[3])
            tinte.discard(None)
            tinte.discard(cale)
            for t in tinte:
                inverse.setdefault(t, set()).add(cale)
        c['inverse'][scop] = (cheie, inverse)
        return inverse


def _cale_backlinks(rel):
    """Calea ceruta, normalizata (`/`, fara `.` si `..`), sau Refuz 400: lipsa, prea lunga, caractere de control, iesita din vault, nu e `.md`."""
    if not isinstance(rel, str) or not rel or len(rel) > MAX_CALE:
        raise Refuz(400, 'lipseste_path', 'path lipseste sau e prea lung')
    if any(ord(c) < 32 for c in rel):
        raise Refuz(400, 'cale_invalida', 'cale invalida')
    rel = rel.replace('\\', '/').lstrip('/')
    if re.match(r'^[A-Za-z]:', rel):
        raise Refuz(400, 'cale_invalida', 'calea trebuie sa fie relativa la vault')
    norm = posixpath.normpath(rel)
    if norm in ('.', '..') or norm.startswith('../'):
        raise Refuz(400, 'cale_invalida', 'calea iese din vault')
    if not norm.lower().endswith('.md'):
        raise Refuz(400, 'nu_e_nota', 'path trebuie sa fie o nota .md')
    return norm


@vault_bp.route('/api/vault/backlinks', methods=['GET'])
@login_required
def vault_backlinks():
    """`{path, links: [{path, title}]}`: notele care leaga spre `?path=` (legaturi markdown `[x](cale.md#ancora)` si `[[nota]]`/`[[nota|text]]`),
    unice, dupa cale, cel mult 50; fara nota insasi. 400 cale invalida, 403 exclusa pentru dispozitiv (inainte de 404, ca `GET /api/vault/note`),
    404 nota nu exista. Aceleasi note si acelasi acces ca arborele: dispozitivul nu vede ca sursa o nota exclusa."""
    try:
        vault = _vault_sau_eroare()
        rn = _cale_backlinks(request.args.get('path'))
    except Refuz as e:
        return _refuz(e)
    _maybe_refresh_vault(vault)
    exclus = _filtru_dispozitiv(vault)
    abspath = _obsidian_safe_path(vault, rn)
    if not abspath:
        return _eroare(404, 'nu_exista', 'Nota nu a fost gasita')
    if exclus and (exclus(rn) or exclus(_rel_oglinda(vault, abspath) or '')):
        return _eroare(403, 'exclus', 'Nota nu se da tokenului de dispozitiv')
    if not os.path.isfile(abspath):
        return _eroare(404, 'nu_exista', 'Nota nu a fost gasita')
    try:
        commit, note, _ = _arbore(vault)
        surse = _inversul_legaturilor(vault, commit, note, exclus).get(rn, ())
    except Refuz as e:
        return _refuz(e)
    titluri = {n['path']: n['title'] for n in note}
    return jsonify({'path': rn, 'links': [{'path': p, 'title': titluri.get(p, '')} for p in sorted(surse)[:MAX_BACKLINKS]]})


# --------------------------------------------------------------------------- salvarea unei note (PUT /api/vault/note)

# Bugetul unei cereri e sub 25 s cu totul: asteptarea lacatului si toate comenzile git impart BUGET_SCRIERE_S (fiecare comanda primeste
# min(timeoutul ei, ce a ramas)); curatarea de dupa un esec (`reset --hard`) are inca CURATARE_S, deci cel mult 20 + 4 = 24 s.
BUGET_SCRIERE_S = 20
CURATARE_S = 4
ASTEPTARE_BLOCARE_S = 5              # cat asteapta o cerere o alta scriere (alta nota, frontmatter, reimprospatare)
TIMEOUT_FETCH_S = 8
TIMEOUT_PUSH_S = 8
TIMEOUT_GIT_LOCAL_S = 4              # reset, ls-files, add, commit, rev-parse: comenzi locale, de ordinul milisecundelor
CAMPURI_NOTA = frozenset(('path', 'content', 'base'))
MAX_CORP_NOTA = 6 * MAX_NOTA_EDITARE + 16 * 1024      # 1 MiB de caractere scapate `\\uXXXX` ocupa 6 MiB in JSON
_RE_REV = re.compile(r'[0-9a-f]{64}')
LITERAL = ['--literal-pathspecs']                     # o nota numita `[x] *.md` nu e un glob: git add / commit / ls-files iau calea ca atare
_RE_PUSH_RESPINS = re.compile(r'\[rejected\]|non-fast-forward|fetch first')


class Conflict(Refuz):
    """409: `base` nu mai e `rev`-ul fisierului. Poarta continutul si `rev`-ul de acum, ca clientul sa-si refaca editarea."""

    def __init__(self, rev, content):
        super().__init__(409, 'conflict', 'conflict')
        self.rev, self.content = rev, content


def _editabila(rel_real, octeti, cerut):
    """`editable` din `GET /api/vault/note`: identitatea asta poate salva calea asta. Dispozitivul niciodata (e refuzat si de regula de prefix)."""
    return not _este_dispozitiv() and motiv_needitabila(rel_real, octeti, cerut) is None


def _corp_nota():
    """(calea normalizata, octetii de scris, base) din corpul cererii, sau Refuz. Cheile necunoscute, tipurile gresite, `base` care nu e un sha256
    hex, NUL in `content`, un surogat izolat dau 400; `content` peste 1 MiB (dupa normalizare, in octeti UTF-8) da 413. Sfarsiturile de linie
    ajung LF (`\\r\\n` si `\\r`) si nota se termina cu un newline."""
    if request.content_length is not None and request.content_length > MAX_CORP_NOTA:
        raise Refuz(413, 'corp_prea_mare', 'corpul depaseste %d MiB' % (MAX_CORP_NOTA // MAX_NOTA_EDITARE))
    brut = request.stream.read(MAX_CORP_NOTA + 1)
    if len(brut) > MAX_CORP_NOTA:
        raise Refuz(413, 'corp_prea_mare', 'corpul depaseste %d MiB' % (MAX_CORP_NOTA // MAX_NOTA_EDITARE))
    try:
        corp = json.loads(brut.decode('utf-8'))
    except (UnicodeDecodeError, ValueError, RecursionError):
        corp = None
    if not isinstance(corp, dict):
        raise Refuz(400, 'corp_invalid', 'corpul trebuie sa fie {"path", "content", "base"}')
    for camp in corp:
        if camp not in CAMPURI_NOTA:
            raise Refuz(400, 'camp_necunoscut', 'camp necunoscut: %s' % str(camp)[:40].encode('ascii', 'backslashreplace').decode())
    for camp in sorted(CAMPURI_NOTA):
        if not isinstance(corp.get(camp), str):
            raise Refuz(400, 'camp_invalid', '%s lipseste sau nu e text' % camp)
    if not _RE_REV.fullmatch(corp['base']):
        raise Refuz(400, 'base_invalid', 'base: sha256 in hex (64 de caractere), `rev`-ul din GET /api/vault/note')
    try:
        corp['path'].encode('utf-8')
        octeti = corp['content'].replace('\r\n', '\n').replace('\r', '\n').encode('utf-8')
    except UnicodeEncodeError:
        raise Refuz(400, 'text_invalid', 'path si content trebuie sa fie UTF-8 valid (fara surogate izolate)') from None
    if '\x00' in corp['content'] or '\x00' in corp['path']:
        raise Refuz(400, 'nul', 'textul nu poate avea caractere NUL')
    if not octeti.endswith(b'\n'):
        octeti += b'\n'
    if len(octeti) > MAX_NOTA_EDITARE:
        raise Refuz(413, 'nota_prea_mare', 'nota depaseste 1 MiB')
    return _normalizeaza(corp['path']), octeti, corp['base']


def _fisier_nota(vault, rn):
    """(calea reala, octetii) ai notei `rn` din oglinda, sau Refuz. 403 (cu motivul in cuvinte) cand calea sau continutul nu se salveaza (zona, tip,
    legatura simbolica, fisier generat, nu e UTF-8), 404 cand nota nu exista: notele noi nu se creeaza pe ruta asta. Verificarea cailor vine inaintea
    existentei, ca la citire."""
    motiv = motiv_needitabila(rn, None, rn)
    if motiv is None:
        real = os.path.realpath(os.path.join(os.path.realpath(vault), *rn.split('/')))
        rel_real = _rel_oglinda(vault, real)
        motiv = 'calea iese din oglinda vault-ului' if rel_real is None else motiv_needitabila(rel_real, None, rn)
    if motiv is not None:
        raise Refuz(403, 'nu_se_salveaza', motiv)
    if not os.path.isfile(real):
        raise Refuz(404, 'nu_exista', 'nota nu exista (notele noi nu se creeaza pe ruta asta)')
    try:
        with open(real, 'rb') as fh:
            octeti = fh.read(MAX_NOTA_EDITARE + 1)
    except OSError:
        logger.exception('vault: nota nu se poate citi pentru salvare')
        raise Refuz(500, 'citire', 'Eroare la citire') from None
    motiv = motiv_needitabila(rel_real, octeti, rn)
    if motiv is not None:
        raise Refuz(403, 'nu_se_salveaza', motiv)
    return real, octeti


class _EsecGit(Exception):
    """O comanda git a esuat sau a depasit bugetul: 503. `pas` spune care; mesajul git (curatat de credentiale) merge doar in log."""

    def __init__(self, pas, detaliu='', cod='git_esuat'):
        super().__init__(pas)
        self.pas, self.detaliu, self.cod = pas, detaliu, cod


def _salveaza_nota(vault, rn, octeti, base, inceput, anexeaza=None, mesaj=None):
    """Scrie nota `rn` in oglinda si o impinge in Knowledge, sub `blocare_vault`; intoarce {path, rev, mtime, commit} sau ridica Refuz/Conflict.

    Pasii: fetch + `reset --hard origin/main`; verificarile pe fisierul de ACUM (nu pe cel de la inceputul cererii); continut identic cu cel de pe disc =
    200 fara commit (si o cerere repetata dupa un raspuns pierdut); `rev` de acum != `base` = 409; scriere, `git add <calea>`, commit ca „PIF Dashboard”,
    `push origin HEAD:main`. Un push respins (`[rejected]`) -> `reset --hard origin/main` si o singura reincercare de la capat (fetch, `base` din nou);
    al doilea esec, orice alta eroare git, timeoutul sau lacatul ocupat -> `reset --hard origin/main` si 503: oglinda ramane curata, iar clientul isi pastreaza textul.

    `anexeaza(octeti_de_acum) -> octeti_noi` (nota de teren): octetii de scris se calculeaza pe fisierul de ACUM, sub lacat, si `base` devine `rev`-ul lui,
    deci o adaugare nu poate da 409; dupa un push respins se recalculeaza pe fisierul reimprospatat. `mesaj` = mesajul comitului (implicit `torqa: edit <cale>`)."""
    limita = inceput + BUGET_SCRIERE_S
    ramura = DEFAULT_VAULT_BRANCH

    def git(args, timeout, curatare=False):
        ramas = limita + (CURATARE_S if curatare else 0) - time.monotonic()
        if ramas <= 0:
            raise subprocess.TimeoutExpired(['git', args[0]], 0)
        return obsidian._git(args, cwd=vault, timeout=min(timeout, ramas))

    def curata():
        try:
            rc, _o, err = git(['reset', '--hard', 'origin/' + ramura], TIMEOUT_GIT_LOCAL_S, curatare=True)
            if rc != 0:
                logger.error('vault: curatarea oglinzii dupa o salvare esuata a dat cod %d: %s', rc, _scurt(err, 160))
        except (subprocess.TimeoutExpired, OSError):
            logger.error('vault: curatarea oglinzii dupa o salvare esuata nu s-a terminat; urmatoarea scriere o reface')

    def ruleaza(pas, args, timeout):
        try:
            rc, out, err = git(args, timeout)
        except subprocess.TimeoutExpired:
            raise _EsecGit(pas, 'depasit', 'timeout') from None
        if rc != 0:
            raise _EsecGit(pas, err or out)
        return out, err

    if not os.path.isdir(os.path.join(vault, '.git')):
        raise Refuz(503, 'fara_git', 'oglinda vault-ului nu e un depozit git')
    asteapta = min(ASTEPTARE_BLOCARE_S, max(0.0, limita - time.monotonic()))
    with blocare_vault(vault, asteapta) as luat:
        if not luat:
            raise Refuz(503, 'ocupat', 'oglinda vault-ului e ocupata cu alta scriere, reincearca')
        murdar = False
        try:
            for incercare in (1, 2):
                ruleaza('fetch', ['fetch', '--', 'origin', ramura], TIMEOUT_FETCH_S)
                ruleaza('reset', ['reset', '--hard', 'origin/' + ramura], TIMEOUT_GIT_LOCAL_S)
                real, curent = _fisier_nota(vault, rn)
                try:
                    ruleaza('ls-files', LITERAL + ['ls-files', '--error-unmatch', '--', rn], TIMEOUT_GIT_LOCAL_S)
                except _EsecGit:
                    raise Refuz(404, 'nu_exista', 'nota nu exista (notele noi nu se creeaza pe ruta asta)') from None
                rev_curent = hashlib.sha256(curent).hexdigest()
                if anexeaza is not None:
                    octeti, base = anexeaza(curent), rev_curent
                if curent == octeti:                                  # nimic de scris; o cerere repetata dupa un raspuns pierdut ajunge aici
                    head, _ = ruleaza('rev-parse', ['rev-parse', 'HEAD'], TIMEOUT_GIT_LOCAL_S)
                    return {'path': rn, 'rev': rev_curent, 'mtime': os.path.getmtime(real), 'commit': head}
                if rev_curent != base:
                    raise Conflict(rev_curent, text_nota(curent))
                murdar = True
                with open(real, 'wb') as fh:
                    fh.write(octeti)
                ruleaza('add', LITERAL + ['add', '--', rn], TIMEOUT_GIT_LOCAL_S)
                ruleaza('commit', LITERAL + VAULT_COMMIT_AUTHOR + ['commit', '-m', mesaj or 'torqa: edit ' + rn, '--', rn], TIMEOUT_GIT_LOCAL_S)
                sha, _ = ruleaza('rev-parse', ['rev-parse', 'HEAD'], TIMEOUT_GIT_LOCAL_S)
                try:
                    ruleaza('push', ['push', 'origin', 'HEAD:' + ramura], TIMEOUT_PUSH_S)
                except _EsecGit as e:
                    if e.cod == 'git_esuat' and _RE_PUSH_RESPINS.search(e.detaliu):
                        logger.warning('vault: push respins la salvarea unei note (incercarea %d)', incercare)
                        if incercare == 1:
                            murdar = False
                            curata()
                            continue
                        e.cod = 'push_respins'
                    raise
                # un `reset --hard` din alt proces (vault-sync) intre commit si push ar fi trimis un HEAD vechi: push-ul „reuseste”, fara sa fi trimis nota
                head, _ = ruleaza('rev-parse', ['rev-parse', 'HEAD'], TIMEOUT_GIT_LOCAL_S)
                if head != sha:
                    raise _EsecGit('verificare', 'HEAD s-a mutat dupa commit')
                murdar = False
                return {'path': rn, 'rev': hashlib.sha256(octeti).hexdigest(), 'mtime': os.path.getmtime(real), 'commit': sha}
        finally:
            if murdar:
                curata()
            obsidian._obsidian_cache.update({'path': None, 'sig': None, 'notes': None})


@vault_bp.route('/api/vault/note', methods=['PUT'])
@login_required
def vault_note_put():
    """`PUT {path, content, base}`: salveaza nota `path` (un `.md` care exista, sub wiki/, notes/ sau inbox/; nu `fault-codes.md`, `parameters.md` sau o nota care
    se declara generata) cu commit si push in Knowledge. `base` = `rev`-ul din `GET /api/vault/note`; daca fisierul s-a schimbat intre timp, 409
    `{error: conflict, code, rev, content}` cu continutul de acum si nimic nu se scrie. 200 `{path, rev, mtime, commit}`; acelasi continut de doua ori (sau continut
    identic cu cel de pe disc) = 200 fara commit nou. 403 cu motivul in cuvinte, 404 la o nota care nu exista (nu se creeaza), 400/413 la un corp gresit,
    503 daca git esueaza, depaseste bugetul de 25 s sau oglinda e ocupata: oglinda ramane curata, clientul isi pastreaza textul si poate retrimite.
    Sesiune (cu CSRF) sau token de masina; tokenul de dispozitiv da 401 (`/api/vault/` e doar citire pentru el). Fara continut sau `base` in log."""
    inceput = time.monotonic()
    try:
        if _este_dispozitiv():                      # plasa a doua: regula de prefix din `utils` il opreste deja
            raise Refuz(403, 'doar_citire', 'tokenul de dispozitiv doar citeste')
        vault = _vault_sau_eroare()
        rn, octeti, base = _corp_nota()
        _fisier_nota(vault, rn)                      # raspuns repede (403/404) fara fetch; verificarea de dinaintea scrierii se face din nou, pe oglinda reimprospatata
        rezultat = _salveaza_nota(vault, rn, octeti, base, inceput)
    except Conflict as e:
        logger.warning('vault: PUT %s -> 409 conflict', request.path)
        return jsonify({'error': 'conflict', 'code': 'conflict', 'rev': e.rev, 'content': e.content}), 409
    except Refuz as e:
        return _refuz(e)
    except _EsecGit as e:
        logger.warning('vault: salvarea unei note a esuat la pasul %s (%s): %s', e.pas, e.cod, _scurt((e.detaliu or '').splitlines()[0] if e.detaliu else '', 160))
        return _eroare(503, e.cod, 'oglinda vault-ului nu a putut fi actualizata (%s); nu s-a scris nimic, retrimite' % e.pas)
    except OSError:
        logger.exception('vault: salvarea unei note a esuat pe disc')
        return _eroare(503, 'disc', 'oglinda vault-ului nu se poate scrie; nu s-a scris nimic, retrimite')
    return jsonify(rezultat), 200


# --------------------------------------------------------------------------- nota de teren (POST /api/vault/nota-teren)

CAMPURI_NOTA_TEREN = frozenset(('path', 'text', 'day', 'time'))
MAX_CORP_NOTA_TEREN = 64 * 1024                 # 4000 de caractere scapate `\uXXXX` (cel mult 12 octeti pe caracter) + cheile
LIMITA_NOTA_TEREN, FEREASTRA_NOTA_TEREN = 60, 3600
MESAJ_NOTA_TEREN = 'Field note in %s'


class _LimitaNotaTeren(LimitaIncercari):
    """Aceeasi limita pe fisier ca la login (comuna workerilor, peste redeploy), dar intr-un fisier propriu (`<baza>.ratelimit.nota-teren`): stergerea
    intrarilor expirate a unei limite cu alta fereastra (5 minute la login) ar goli fereastra de o ora."""

    @property
    def cale(self):
        return self._cale or cale_implicita() + '.nota-teren'


limita_nota_teren = _LimitaNotaTeren(LIMITA_NOTA_TEREN, FEREASTRA_NOTA_TEREN)


def _identitate_scriere():
    """`sesiune` (cookie-ul lui Ion), `masina` (PIF_API_TOKEN) sau `dispozitiv` (PIF_DEVICE_TOKEN): cosul limitei de pe nota de teren."""
    from flask import g
    if 'authenticated' in session:
        return 'sesiune'
    return 'masina' if getattr(g, 'api_token_scope', None) == 'full' else 'dispozitiv'


def _capacitati_nota(rel_real, octeti, cerut):
    """Chei in plus pe `GET /api/vault/note`: `nota_teren` (bool) doar pe fisierele `notes.md` de proiect; true cand `POST /api/vault/nota-teren` ar primi calea
    asta (nota se poate salva si nu se declara generata). Cheia lipseste pe orice alta nota, ca un client sa se poata baza pe prezenta ei."""
    if vault_nota_teren.cale_nota_teren(rel_real) is None:
        return {}
    return {'nota_teren': motiv_needitabila(rel_real, octeti, cerut) is None}


def _corp_nota_teren():
    """(calea normalizata, zi, ora, text) din corpul cererii, sau Refuz 400/413. Exact cheile `path`, `text`, `day`, `time`, toate text; `text` 1-4000 de
    caractere dupa taiere, fara NUL si fara surogate izolate; `day` = `DD.MM.YYYY` (o zi din calendar), `time` = `HH:MM`; `path` exact `wiki/job/projects/<client>/<slug>/notes.md`
    (fara `.` sau `..` printre componente). Nimic din corp nu ajunge in log."""
    if request.content_length is not None and request.content_length > MAX_CORP_NOTA_TEREN:
        raise Refuz(413, 'corp_prea_mare', 'corpul depaseste %d KiB' % (MAX_CORP_NOTA_TEREN // 1024))
    brut = request.stream.read(MAX_CORP_NOTA_TEREN + 1)
    if len(brut) > MAX_CORP_NOTA_TEREN:
        raise Refuz(413, 'corp_prea_mare', 'corpul depaseste %d KiB' % (MAX_CORP_NOTA_TEREN // 1024))
    try:
        corp = json.loads(brut.decode('utf-8'))
    except (UnicodeDecodeError, ValueError, RecursionError):
        corp = None
    if not isinstance(corp, dict):
        raise Refuz(400, 'corp_invalid', 'corpul trebuie sa fie {"path", "text", "day", "time"}')
    if any(camp not in CAMPURI_NOTA_TEREN for camp in corp):
        raise Refuz(400, 'camp_necunoscut', 'camp necunoscut (sunt permise path, text, day, time)')
    for camp in sorted(CAMPURI_NOTA_TEREN):
        if not isinstance(corp.get(camp), str):
            raise Refuz(400, 'camp_invalid', '%s lipseste sau nu e text' % camp)
    try:
        for camp in CAMPURI_NOTA_TEREN:
            corp[camp].encode('utf-8')
    except UnicodeEncodeError:
        raise Refuz(400, 'text_invalid', 'campurile trebuie sa fie UTF-8 valid (fara surogate izolate)') from None
    if any('\x00' in corp[camp] for camp in CAMPURI_NOTA_TEREN):
        raise Refuz(400, 'nul', 'textul nu poate avea caractere NUL')
    text = vault_nota_teren.taie(corp['text'])
    if not text:
        raise Refuz(400, 'text_gol', 'text e gol')
    if len(text) > vault_nota_teren.LUNGIME_MAX_TEXT:
        raise Refuz(400, 'text_lung', 'text are peste %d de caractere' % vault_nota_teren.LUNGIME_MAX_TEXT)
    if not vault_nota_teren.zi_valida(corp['day']):
        raise Refuz(400, 'zi_invalida', 'day trebuie sa fie o zi DD.MM.YYYY')
    if not vault_nota_teren.ora_valida(corp['time']):
        raise Refuz(400, 'ora_invalida', 'time trebuie sa fie HH:MM')
    if any(p in ('.', '..') for p in re.split(r'[\\/]', corp['path'])):
        raise Refuz(400, 'cale_invalida', 'calea nu poate avea componente `.` sau `..`')
    rn = _normalizeaza(corp['path'])
    if vault_nota_teren.cale_nota_teren(rn) is None:
        raise Refuz(400, 'cale_invalida', 'path trebuie sa fie wiki/job/projects/<client>/<slug>/notes.md')
    return rn, corp['day'], corp['time'], text


@vault_bp.route('/api/vault/nota-teren', methods=['POST'])
@login_required
def vault_nota_teren_post():
    """`POST {path, text, day, time}`: adauga `**HH:MM** text` sub antetul `## [DD.MM.YYYY]` al zilei in `notes.md` al unui proiect (aceeasi inserare ca
    `pifVaultFieldNoteInsert` din Torqa, `blueprints/vault_nota_teren.py`), cu commit „Field note in <slug>” si push in Knowledge, sub acelasi lacat si pe aceeasi
    cale de salvare ca `PUT /api/vault/note`. Fisierul se citeste sub lacat, deci nu exista `base` si nu exista 409. 201 `{path, rev}`; daca linia exacta `**HH:MM** text` e deja sub antetul zilei (retrimitere dupa un raspuns pierdut): 201 cu `rev`-ul de acum, `exista: true`, fara commit. 400 la corp, camp sau cale gresite,
    403 `exclus` (dispozitivul, cale din lista de excluderi) sau `nu_se_salveaza`, 404 cand nota nu exista (nu se creeaza), 413 daca nota ar depasi 1 MiB, 429 peste
    60 pe ora pe identitate (sesiune, masina, dispozitiv; numara cererile valide), 503 la git, lacat sau disc: oglinda ramane curata si nimic nu se scrie.
    Sesiune (cu CSRF), token de masina sau token de dispozitiv. Idempotenta pe linia exacta: aceeasi zi, acelasi minut si acelasi text a doua oara nu se mai scrie (alt minut, alta zi sau alt text se adauga). Textul nu intra in log."""
    inceput = time.monotonic()
    try:
        vault = _vault_sau_eroare()
        rn, zi, ora, text = _corp_nota_teren()
        if _este_dispozitiv():                      # inainte de existenta: 403 si 404 nu arata dispozitivului ce fisiere exista
            real = os.path.realpath(os.path.join(os.path.realpath(vault), *rn.split('/')))
            exclus = _filtru_exclus(vault)
            if exclus(rn) or exclus(_rel_oglinda(vault, real) or ''):
                raise Refuz(403, 'exclus', 'nota nu se da tokenului de dispozitiv')
        _fisier_nota(vault, rn)                      # 403/404 repede, fara fetch; se repeta pe oglinda reimprospatata, sub lacat
        if not limita_nota_teren.permite(_identitate_scriere()):
            return _eroare(429, 'prea_multe', 'cel mult %d note de teren pe ora' % LIMITA_NOTA_TEREN, Retry_After=FEREASTRA_NOTA_TEREN)

        gasita = []                                  # ultima trecere a lui `anexeaza`: linia exista deja sub antetul zilei (retrimitere)

        def anexeaza(curent):
            gasita[:] = [vault_nota_teren.exista(curent.decode('utf-8'), zi, ora, text)]
            if gasita[0]:
                return curent                        # nimic de scris: `_salveaza_nota` intoarce `rev`-ul de acum, fara commit
            octeti = vault_nota_teren.insereaza(curent.decode('utf-8'), zi, ora, text).encode('utf-8')
            if len(octeti) > MAX_NOTA_EDITARE:
                raise Refuz(413, 'nota_prea_mare', 'nota ar depasi 1 MiB')
            return octeti

        slug = vault_nota_teren.cale_nota_teren(rn)[1]
        rezultat = _salveaza_nota(vault, rn, None, None, inceput, anexeaza=anexeaza, mesaj=MESAJ_NOTA_TEREN % slug)
    except Refuz as e:
        return _refuz(e)
    except _EsecGit as e:
        logger.warning('vault: nota de teren a esuat la pasul %s (%s): %s', e.pas, e.cod, _scurt((e.detaliu or '').splitlines()[0] if e.detaliu else '', 160))
        return _eroare(503, e.cod, 'oglinda vault-ului nu a putut fi actualizata (%s); nu s-a scris nimic, retrimite' % e.pas)
    except OSError:
        logger.exception('vault: nota de teren a esuat pe disc')
        return _eroare(503, 'disc', 'oglinda vault-ului nu se poate scrie; nu s-a scris nimic, retrimite')
    corp = {'path': rezultat['path'], 'rev': rezultat['rev']}
    if gasita and gasita[0]:
        corp['exista'] = True
    return jsonify(corp), 201


# --------------------------------------------------------------------------- acasa, familie, cod

# Dosarele-tema din `wiki/job/` care NU sunt familii de echipament (la 2026-12-07: 10 teme si 36 de familii). Familie = orice alt
# subdosar direct al lui `wiki/job/echipamente/` sau, in asezarea de dinainte de 2026-12-15, al lui `wiki/job/`; o tema noua se adauga
# aici, altfel ar aparea in lista de familii. `echipamente` si `cunostinte` sunt grupele din 2026-12-15 (Knowledge,
# `references/decizii/`): familiile sub `echipamente/`, teoria, protocoalele, siguranta si standardele sub `cunostinte/`.
TEME_JOB = frozenset(('contacte', 'cunostinte', 'echipamente', 'meta', 'motoare', 'ofertare-support', 'projects', 'protocols', 'safety',
                      'standards', 'team', 'theory'))
DIR_JOB = 'wiki/job/'
DIR_ECHIPAMENTE = DIR_JOB + 'echipamente/'
RE_PROIECT = re.compile(r'^wiki/job/projects/([^/]+)/([^/]+)/README\.md$')       # dosarul unui proiect: <client>/<slug>/README.md
MAX_NUME_FAMILIE = 80                                      # cat poate avea numele afisat al unei familii (`references/data/familii.json`)
MAX_FAMILII_JSON = 256 * 1024
TABELE = (('faults', 'fault-codes.md'), ('parameters', 'parameters.md'))        # tabelele generate ale unei familii
ZILE_NOU, MAX_NOU, MAX_NOU_TINUT = 30, 20, 300             # „nou in vault”: fereastra, cat se intoarce, cat se tine in cache (dupa filtrul dispozitivului)
REINNOIRE_NOU_S = 3600                                     # fereastra de 30 de zile aluneca: lista se reface cel mult odata pe ora si la fiecare HEAD nou
MIN_COD, MAX_COD = 2, 40
MAX_REZ_COD, MAX_MENTIUNI, MAX_FRAGMENT = 20, 10, 200
DOCURI_INDEX = {'fault-codes': 'faults', 'parameters': 'parameters'}      # `?doc=` al indexului -> cheia din TABELE
LIMITA_IMPLICIT_INDEX, LIMITA_MAX_INDEX, OFFSET_MAX_INDEX = 50, 100, 10 ** 7
MAX_CELULA_INDEX = 120                                    # o celula scurta a indexului nu trece de atat (taiata cu `…`); numele, de 200
MAX_NUME_INDEX = 200
COLOANE_LUNGI = frozenset(('cauza', 'remediu', 'aux / detalii'))       # nu intra in indexul `/api/vault/codes` (dupa antet, fara diacritice)
RE_CAT = re.compile(r'^[a-z0-9][a-z0-9-]{0,59}$')
MAX_TABEL = 20 * 1024 * 1024                              # un tabel mai mare nu se parseaza (cel mai mare de azi: 880 KB)
MAX_NOTA_CORP = 4 * 1024 * 1024                           # o nota mai mare nu intra in corpul de cautare al mentiunilor
CAI_TABELE = frozenset(nume for _, nume in TABELE)

_deriv_lock = threading.RLock()
# Ce se deriva din oglinda, cheiat pe commit-ul HEAD (ca `_tree_cache`): proiectele, familiile, tabelele parsate pe familie, „nou in vault”.
_deriv = {'vault': None, 'commit': None, 'proiecte': None, 'familii': None, 'tabele': {}, 'schimbari': None, 'nume': None, 'nume_sig': None}
_corp_lock = threading.Lock()
# Notele din wiki/job/ (bytes), pentru mentiuni; pastrate peste commit-uri cat fisierul are aceeasi data si marime.
_corp_cache = {'vault': None, 'commit': None, 'fisiere': {}}


def _cache_deriv(vault, commit):
    """Cache-ul derivat, golit cand se schimba oglinda sau HEAD. Apelantul tine `_deriv_lock`."""
    if _deriv['vault'] != vault or _deriv['commit'] != commit:
        _deriv.update(vault=vault, commit=commit, proiecte=None, familii=None, tabele={}, schimbari=None, nume=None, nume_sig=None)
    return _deriv


def _ascuns(cale):
    return any(p.startswith('.') for p in cale.split('/'))


def _citeste_bucata(vault, rel, limita):
    """Primii `limita` octeti ai unui fisier din oglinda, ca text (UTF-8 cu inlocuire); '' daca nu se poate citi."""
    try:
        with open(os.path.join(vault, *rel.split('/')), 'rb') as fh:
            return fh.read(limita).decode('utf-8', errors='replace')
    except OSError:
        return ''


# ----- frontmatter-ul dosarului de proiect

def _frontmatter(text):
    """{cheie: text | [text]} din blocul `---` de la inceputul textului. O lista in forma bloc (`cheie:` urmat de `- a`) iese lista;
    forma inline (`[a, b]`) ramane text si o desface `_lista_familii`. Nu e un parser YAML: doar cheile de pe primul nivel."""
    linii = text.lstrip('﻿').split('\n')
    if not linii or linii[0].strip() != '---':
        return {}
    fm, cheie = {}, None
    for linie in linii[1:]:
        linie = linie.rstrip('\r')
        if linie.strip() == '---':
            break
        m = re.match(r'^([A-Za-z_][\w-]*):\s*(.*)$', linie)
        if m:
            cheie = m[1]
            fm[cheie] = m[2].strip()
            continue
        item = re.match(r'^\s*-\s+(.*)$', linie)
        if item and cheie is not None:
            if fm[cheie] == '':
                fm[cheie] = []
            if isinstance(fm[cheie], list):
                fm[cheie].append(item[1].strip())
    return fm


def _scalar(valoare):
    """Textul unei valori de frontmatter, fara ghilimele; None pentru gol, `null`, `none`, `~` sau ce nu e text."""
    if not isinstance(valoare, str):
        return None
    v = valoare.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in '"\'':
        v = v[1:-1].strip()
    return None if not v or v.lower() in ('null', 'none', '~') else v


def _lista_familii(valoare):
    """Familiile dintr-un `familii:` (inline `[a, b]`, bloc sau o singura valoare); doar sluguri valide, fara dubluri."""
    if isinstance(valoare, str):
        v = valoare.strip()
        elemente = v[1:-1].split(',') if v.startswith('[') and v.endswith(']') else [v]
    elif isinstance(valoare, list):
        elemente = valoare
    else:
        return []
    iesire = []
    for e in elemente:
        e = _scalar(e)
        if e and RE_FAMILIE.match(e) and e not in iesire:
            iesire.append(e)
    return iesire


# ----- proiecte si familii (din arbore)

def _familie_din_job(cale):
    """(familie, dosarul ei cu `/` la final) pentru o nota `wiki/job/echipamente/<familie>/...` sau, in asezarea veche,
    `wiki/job/<familie>/...`; (None, None) pentru o tema, un fisier pus direct in dosar sau o cale din afara lui `wiki/job/`.
    Ambele forme se citesc, ca mutarea familiilor sa nu goleasca paginile de familie si cautarea."""
    parti = cale.split('/')
    if parti[:2] != ['wiki', 'job']:
        return None, None
    i = 3 if parti[2:3] == ['echipamente'] else 2
    if len(parti) < i + 2 or parti[i] in TEME_JOB or not RE_FAMILIE.match(parti[i]):
        return None, None
    return parti[i], '/'.join(parti[:i + 1]) + '/'


def _dosare_familie(familie):
    """Cele doua locuri in care poate sta dosarul unei familii, cel nou intai."""
    return (DIR_ECHIPAMENTE + familie + '/', DIR_JOB + familie + '/')


def _familie_exclusa(exclus, familie):
    """True daca dosarul familiei, in oricare loc, e exclus pentru dispozitiv."""
    return any(exclus(d[:-1]) for d in _dosare_familie(familie))


def _proiecte_si_familii(vault, commit, note):
    """(proiecte, familii) pentru HEAD, FARA filtrul dispozitivului (il aplica ruta).
    proiecte: [{path, title, client, slug, status, families, dashboard_id}], dupa cale; client si slug sunt din cale, restul din
    frontmatter-ul README-ului (primul heading da titlul). familii: {slug: {'notes': [{path,title,role,mtime}]}}; o nota e orice
    `.md` urmarit de git sub `wiki/job/echipamente/<familie>/` sau `wiki/job/<familie>/`, `role` = calea fata de dosarul familiei fara `.md`
    (`commissioning`, `cases/<nume>`); `dir` = dosarul familiei (cel nou, cand o familie are note in ambele).
    Numele afisat al familiei nu e aici: il da `_nume_familii`."""
    with _deriv_lock:
        c = _cache_deriv(vault, commit)
        if c['proiecte'] is not None:
            return c['proiecte'], c['familii']
        proiecte, familii = [], {}
        for n in note:
            cale = n['path']
            if not cale.startswith(DIR_JOB) or _ascuns(cale):
                continue
            m = RE_PROIECT.match(cale)
            if m:
                fm = _frontmatter(_citeste_bucata(vault, cale, 8192))
                titlu = n['title'] if n['title'] != 'README' else m[2]
                proiecte.append({'path': cale, 'title': titlu, 'client': m[1], 'slug': m[2], 'status': _scalar(fm.get('status')),
                                 'families': _lista_familii(fm.get('familii')), 'dashboard_id': _scalar(fm.get('dashboard_id'))})
            familie, dosar = _familie_din_job(cale)
            if familie is None:
                continue
            f = familii.setdefault(familie, {'notes': [], 'dir': dosar})
            if dosar.startswith(DIR_ECHIPAMENTE):
                f['dir'] = dosar
            f['notes'].append({'path': cale, 'title': n['title'], 'role': cale[len(dosar):-3], 'mtime': n['mtime']})
        proiecte.sort(key=lambda p: p['path'].lower())
        for f in familii.values():
            f['notes'].sort(key=lambda x: x['path'].lower())
        c['proiecte'], c['familii'] = proiecte, familii
        return proiecte, familii


def _nume_familii(vault, commit):
    """{slug: nume afisat} din `references/data/familii.json` (un obiect `{"<slug>": "<nume>"}`), citit o data pe HEAD (si recitit daca
    fisierul isi schimba data sau marimea). Doar valorile care sunt text nevid de cel mult MAX_NUME_FAMILIE caractere; fisier lipsa, ilizibil,
    care iese din oglinda sau JSON stricat = {} (titlurile ies null), fara eroare. Fisierul e doar al serverului: `FAMILII_FILE` e in minimul
    de excluderi, deci dispozitivul nu-l citeste ca fisier."""
    cale = os.path.join(vault, *FAMILII_FILE.split('/'))
    try:
        st = os.stat(cale)
        sig = (st.st_mtime_ns, st.st_size)
    except OSError:
        sig = None
    with _deriv_lock:
        c = _cache_deriv(vault, commit)
        if c['nume'] is not None and c['nume_sig'] == sig:
            return c['nume']
        nume = {}
        if sig is not None and st.st_size <= MAX_FAMILII_JSON:
            try:
                real = os.path.realpath(cale)
                if not real.startswith(os.path.realpath(vault) + os.sep):
                    raise OSError('in afara oglinzii')
                with open(real, 'r', encoding='utf-8-sig') as fh:
                    brut = json.load(fh)
                if isinstance(brut, dict):
                    nume = {k: v.strip() for k, v in brut.items()
                            if isinstance(k, str) and isinstance(v, str) and v.strip() and len(v) <= MAX_NUME_FAMILIE}
            except (OSError, ValueError):
                logger.warning('vault: %s nu se poate citi; numele familiilor raman null', FAMILII_FILE)
        c['nume'], c['nume_sig'] = nume, sig
        return nume


DIR_MANUALE = 'manuale'            # din 2026-12-13 familiile stau in `raw/manuale/<familie>/`; pana se muta arhiva, in `raw/<familie>/`


def _familie_din_raw(cale):
    """(familie, restul caii ca lista) pentru un fisier `raw/manuale/<familie>/...` sau, in asezarea veche, `raw/<familie>/...`;
    (None, []) pentru un fisier pus direct in `raw/` sau in `raw/manuale/`. Ambele forme se citesc, ca mutarea arhivei sa nu lase
    paginile de familie goale (`Knowledge/references/decizii/2026-12-13-restructurare-vault.md`)."""
    parti = cale.split('/')
    inceput = 2 if parti[1:2] == [DIR_MANUALE] else 1
    if len(parti) < inceput + 2:
        return None, []
    return parti[inceput], parti[inceput + 1:]


def _prefixe_familie(familie):
    """Cele doua locuri in care pot sta manualele unei familii, cel nou intai."""
    return ('raw/%s/%s/' % (DIR_MANUALE, familie), 'raw/%s/' % familie)


def _manuale_pe_familie(existente):
    """{familie: numar de fisiere} din lista lui `/api/vault/raw` (`raw/manuale/<familie>/...` sau `raw/<familie>/...`, recursiv)."""
    numar = {}
    for e in existente:
        familie = _familie_din_raw(e['path'])[0]
        if familie:
            numar[familie] = numar.get(familie, 0) + 1
    return numar


# ----- „nou in vault”

def _schimbari(vault, commit, note):
    """(lista, disponibila): notele `.md` din wiki/ si notes/ adaugate sau modificate in ultimele ZILE_NOU zile dupa git-ul oglinzii,
    cele mai noi intai, o cale o data: [{path, title, kind, at}]. `at` = ultima atingere (ISO UTC); `kind` = 'added' daca cea mai veche
    atingere din fereastra a adaugat fisierul, altfel 'modified'. Redenumirile apar ca fisier adaugat (`--no-renames`). Doar caile care
    exista acum in arbore.
    Oglinda de pe server se aduce cu istoric de 45 de zile (`obsidian._fetch_vault`), deci superficiala: radacina ei e comitul de la granita,
    care „adauga” tot vault-ul (si cu `--depth 1`, daca `--shallow-since` pica). Acolo comitul fara parinte se sare; daca nu ramane niciun comit folosibil,
    `disponibila` e False si lista goala, ca o lista inventata sa nu treaca drept adevar."""
    acum = time.time()
    with _deriv_lock:
        c = _cache_deriv(vault, commit)
        s = c['schimbari']
        if s is not None and acum - s['la'] < REINNOIRE_NOU_S:
            return s['lista'], s['disponibila']
        taiere = int(acum) - ZILE_NOU * 86400
        superficial = os.path.exists(os.path.join(vault, '.git', 'shallow'))
        brut = _git_octeti(vault, ['-c', 'core.quotepath=off', 'log', '--since=@%d' % taiere, '--no-renames', '--no-merges',
                                   '--diff-filter=AM', '--name-status', '--format=%x01%ct %P', '--', 'wiki', 'notes'])
        titluri = {n['path']: n['title'] for n in note
                   if n['path'].startswith(('wiki/', 'notes/')) and not _ascuns(n['path'])}
        stare = {}                                       # cale -> [ultima atingere, cea mai veche, starea la cea mai veche]
        ct, folosibile = None, 0
        for linie in brut.decode('utf-8', 'replace').split('\n'):
            if linie.startswith('\x01'):
                ct_text, _, parinti = linie[1:].partition(' ')
                ct = int(ct_text) if ct_text.isdigit() else None
                if ct is not None and superficial and not parinti.strip():
                    ct = None                            # comitul de la granita: tot vault-ul „adaugat”, nu o schimbare
                if ct is not None:
                    folosibile += 1
                continue
            if ct is None or not linie:
                continue
            st, _, cale = linie.partition('\t')
            if st not in ('A', 'M') or cale not in titluri or not cale.endswith('.md'):
                continue
            r = stare.get(cale)
            if r is None:
                stare[cale] = [ct, ct, st]
            else:
                r[0] = max(r[0], ct)
                if ct <= r[1]:                           # git da comiturile de la cel mai nou; la aceeasi secunda, cel vazut mai tarziu e cel mai vechi
                    r[1], r[2] = ct, st
        lista = [{'path': cale, 'title': titluri[cale], 'kind': 'added' if r[2] == 'A' else 'modified',
                  'at': datetime.fromtimestamp(r[0], timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}
                 for cale, r in stare.items()]
        lista.sort(key=lambda x: x['path'])
        lista.sort(key=lambda x: x['at'], reverse=True)
        lista = lista[:MAX_NOU_TINUT]
        disponibila = (not superficial) or folosibile > 0
        c['schimbari'] = {'la': acum, 'lista': lista, 'disponibila': disponibila}
        return lista, disponibila


# ----- tabelele generate (fault-codes.md, parameters.md)

_RE_EDITIE = re.compile(r'^>\s*\*\*(Edi[^:*\s]*sur[^:*\s]*|Sursa):\*\*\s*(.+?)\s*$')
_RE_SEPARATOR = re.compile(r'^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?$')


def _editie(linii):
    """Textul randului „Ediția-sursă” din antet, fara marcaj markdown si fara explicatia de dupa ` — `. Tabelele compilate din ledger
    (ACS880) n-au randul asta, ci „Sursa”: se ia ea, pana la `, fișierul din`. None daca nu e niciunul."""
    gasite = {}
    for linie in linii[:60]:
        m = _RE_EDITIE.match(linie.rstrip('\r'))
        if m:
            gasite.setdefault('sursa' if m[1] == 'Sursa' else 'editie', m[2])
    text = gasite.get('editie') or gasite.get('sursa')
    if not text:
        return None
    text = text.replace('`', '').replace('**', '')
    text = re.sub(r'\s+—\s+.*$', '', text)
    text = re.sub(r',\s*fi\S*ierul din.*$', '', text)
    return text.strip(' .,;') or None


FRAZA_INGHETAT = 'nu se mai intretine'        # in antetul unui tabel inghetat: „Tabelul nu se mai intretine” (baza e inghetata din mai 2026)


def _inghetat(linii):
    """True daca antetul tabelului (liniile de dinaintea primului rand `|`, cel mult 60) spune ca tabelul nu se mai intretine. Fara diacritice,
    fara majuscule, fara marcaj markdown (`**`, `` ` ``, `> ` la inceput de rand); fraza poate fi rupta pe doua randuri."""
    antet = []
    for linie in linii[:60]:
        if linie.startswith('|'):
            break
        antet.append(re.sub(r'^\s*>\s?', '', linie.rstrip('\r')))
    text = unicodedata.normalize('NFKD', ' '.join(antet)).casefold()
    text = ''.join(c for c in text if not unicodedata.combining(c)).replace('*', '').replace('`', '')
    return FRAZA_INGHETAT in ' '.join(text.split())


def _celule(linie):
    """Celulele unui rand de tabel markdown; `\\|` ramane `|` in interiorul celulei."""
    s = linie.strip()
    s = s[1:] if s.startswith('|') else s
    s = s[:-1] if s.endswith('|') and not s.endswith('\\|') else s
    return [c.strip().replace('\\|', '|') for c in re.split(r'(?<!\\)\|', s)]


_RE_GRUP_INDEX = re.compile(r'^(\d{1,3})\.(\d{1,3})$')


def _chei_cod(celula):
    """Formele sub care se potriveste un cod: celula intreaga si fiecare parte dintre `/` (Lenze: `0x2C01 / 11265`), fara spatii si
    fara majuscule. Un parametru ABB `grup.index` (`1.7`) primeste si formele cu zero in fata (`01.07`, `01.7`, `1.07`): tabelele generate
    au pierdut zerourile (ACS880: `1.7` pentru 01.07 si `99.3` pentru 99.03; ACS580: `1.07`), iar manualul si Ion scriu `01.07`."""
    chei = []

    def adauga(k):
        if k and k not in chei:
            chei.append(k)
    for forma in [celula] + celula.split('/'):
        k = re.sub(r'\s+', '', forma).lower()
        adauga(k)
        m = _RE_GRUP_INDEX.match(k)
        if m:
            g, i = int(m[1]), int(m[2])
            for fg in ('%d' % g, '%02d' % g):
                for fi in ('%d' % i, '%02d' % i):
                    adauga('%s.%s' % (fg, fi))
    return tuple(chei)


_RE_NUMAR_TITLU = re.compile(r'\s*\(\s*\d[\d.,\s]*\)\s*$')


def _titlu_sectiune(linie):
    """Textul unui titlu H2 (`## Faults (694)` -> `Faults`), fara numarul din paranteza de la capat; None daca linia nu e H2 (`###` nu e)."""
    if not linie.startswith('## '):
        return None
    return _RE_NUMAR_TITLU.sub('', linie[3:].strip()).strip()


def _parseaza_tabel(text):
    """(editie, randuri, inghetat): `inghetat` = `_inghetat` pe antet; randuri = [(linie 1-based din fisier, antet, celule, chei, sectiune)] pentru fiecare rand de date al fiecarui tabel din
    fisier; fiecare sectiune are antetul ei (`| Cod | Nume | ... |` urmat de `|---|`), iar randul primeste antetul ultimei sectiuni. Un rand
    cu alt numar de celule decat antetul se aduce la acelasi numar (surplusul se uneste in ultima celula, lipsa se completeaza cu '').
    `sectiune` = titlul H2 de deasupra randului, fara numarul din paranteza (`Faults (694)` -> `Faults`), sau None daca nu e niciun H2 inainte."""
    linii = text.split('\n')
    editie, inghetat = _editie(linii), _inghetat(linii)
    randuri, antet, sectiune = [], None, None
    i = 0
    while i < len(linii):
        linie = linii[i].rstrip('\r')
        titlu = _titlu_sectiune(linie)
        if titlu is not None:
            sectiune = titlu
        if linie.startswith('|'):
            if i + 1 < len(linii) and _RE_SEPARATOR.match(linii[i + 1].strip()):
                antet = tuple(_celule(linie))
                i += 2
                continue
            if antet is not None:
                celule = _celule(linie)
                if len(celule) > len(antet):
                    celule = celule[:len(antet) - 1] + [' | '.join(celule[len(antet) - 1:])]
                celule += [''] * (len(antet) - len(celule))
                randuri.append((i + 1, antet, celule, _chei_cod(celule[0]), sectiune))
        i += 1
    return editie, randuri, inghetat


def _slug_cat(titlu):
    """Slug stabil al unui titlu de sectiune: fara diacritice, litere mici, cifre, `-` intre grupuri (`I/O` -> `i-o`, `Safety messages` ->
    `safety-messages`); `sectiune` daca nu ramane nimic."""
    t = unicodedata.normalize('NFKD', titlu)
    t = ''.join(c for c in t if not unicodedata.combining(c)).lower()
    return re.sub(r'[^a-z0-9]+', '-', t).strip('-')[:60].strip('-') or 'sectiune'


def _categorii(randuri):
    """(cats, {id: titlu}) pentru un tabel parsat: sectiunile H2 care au randuri, in ordinea fisierului, `cats` = [{id, label, count}]. Doua titluri
    egale (necontigue) fac o singura categorie; doua titluri cu acelasi slug primesc `-2`, `-3`. Sub doua sectiuni cu randuri `cats` e [] (un
    document cu o singura sectiune nu are ce filtra), iar randurile de dinaintea primului H2 nu apartin niciunei categorii."""
    numar = {}
    for r in randuri:
        if r[4] is not None:
            numar[r[4]] = numar.get(r[4], 0) + 1
    if len(numar) < 2:
        return [], {}
    cats, titluri = [], {}
    for titlu, n in numar.items():
        baza = _slug_cat(titlu)
        idc, k = baza, 2
        while idc in titluri:
            idc = '%s-%d' % (baza[:56].rstrip('-'), k)
            k += 1
        titluri[idc] = titlu
        cats.append({'id': idc, 'label': titlu, 'count': n})
    return cats, titluri


def _tabele_familie(vault, commit, note, familie):
    """{'faults': tabel | None, 'parameters': tabel | None} pentru o familie, parsate o data pe HEAD. tabel = {path, edition, stale, rows, randuri,
    cats, cat_titluri} (`cats`/`cat_titluri`: vezi `_categorii`)."""
    with _deriv_lock:
        c = _cache_deriv(vault, commit)
        if familie in c['tabele']:
            return c['tabele'][familie]
        dosare = _dosare_familie(familie)
        marimi = {n['path']: n['size'] for n in note if n['path'].startswith(dosare)}
        rez = {}
        for cheie, nume in TABELE:
            cale = next((d + nume for d in dosare if d + nume in marimi), dosare[0] + nume)
            if cale not in marimi or marimi[cale] > MAX_TABEL:
                rez[cheie] = None
                continue
            try:
                with open(os.path.join(vault, *cale.split('/')), 'rb') as fh:
                    text = fh.read().decode('utf-8', errors='replace')
            except OSError:
                rez[cheie] = None
                continue
            editie, randuri, inghetat = _parseaza_tabel(text)
            cats, titluri = _categorii(randuri)
            rez[cheie] = {'path': cale, 'edition': editie, 'stale': inghetat, 'rows': len(randuri), 'randuri': randuri,
                          'cats': cats, 'cat_titluri': titluri}
        c['tabele'][familie] = rez
        return rez


def _randuri_cod(tabele, qn, exclus):
    """Randurile al caror prim camp e codul: intai potrivirea exacta (cu oricare dintre `chei`), apoi cele care incep cu `qn`; cel mult
    MAX_REZ_COD. Un tabel exclus pentru dispozitiv nu se citeste."""
    exacte, prefix = [], []
    for cheie, _ in TABELE:
        t = tabele.get(cheie)
        if not t or (exclus and exclus(t['path'])):
            continue
        for linie, antet, celule, chei, _ in t['randuri']:
            if qn in chei:
                lista = exacte
            elif any(k.startswith(qn) for k in chei):
                lista = prefix
            else:
                continue
            lista.append({'table': cheie, 'path': t['path'], 'line': linie, 'code': celule[0], 'columns': list(antet),
                          'cells': list(celule), 'edition': t['edition'], 'stale': t['stale']})
    return (exacte + prefix)[:MAX_REZ_COD]


def _norm_antet(text):
    t = unicodedata.normalize('NFKD', text)
    return ' '.join(''.join(c for c in t if not unicodedata.combining(c)).casefold().split())


def _taie(text, n):
    return text if len(text) <= n else text[:n - 1].rstrip() + '…'


def _rand_index(cheie, t, rand):
    """Un rand usor al indexului: {table, path, line, code, name, columns, cells}. `columns`/`cells` sunt aliniate si pastreaza coloana 0 (codul),
    coloana 1 (numele) si coloanele scurte ale tabelului (Reactie, Confirmare, Acces, Tip, Default, Min, Max, Unit, Hex, Pag., Tier), fara cele lungi
    (`COLOANE_LUNGI`: Cauza, Remediu, Aux / detalii); o celula e taiata la MAX_CELULA_INDEX caractere (numele la MAX_NUME_INDEX)."""
    linie, antet, celule, _, _ = rand
    pastrate = [k for k in range(len(antet)) if k < 2 or _norm_antet(antet[k]) not in COLOANE_LUNGI]
    cells = [_taie(celule[k], MAX_NUME_INDEX if k < 2 else MAX_CELULA_INDEX) for k in pastrate]
    return {'table': cheie, 'path': t['path'], 'line': linie, 'code': cells[0], 'name': cells[1] if len(cells) > 1 else '',
            'columns': [antet[k] for k in pastrate], 'cells': cells}


# ----- mentiuni ale unui cod in wiki/job

_CAR_COD = frozenset(b'abcdefghijklmnopqrstuvwxyz0123456789_')      # dupa `bytes.lower()`
_CIFRE = frozenset(b'0123456789')


def _corp_job(vault, commit, note):
    """{cale: continut (bytes)} pentru notele `.md` din wiki/job/, pe HEAD. Un fisier neschimbat (data, marime) nu se reciteste la un
    commit nou. Doar fisiere obisnuite urmarite de git (arborele nu le are pe celelalte)."""
    with _corp_lock:
        c = _corp_cache
        if c['vault'] == vault and c['commit'] == commit:
            return {cale: v[2] for cale, v in c['fisiere'].items()}
        vechi = c['fisiere'] if c['vault'] == vault else {}
        noi = {}
        for n in note:
            cale = n['path']
            if not cale.startswith(DIR_JOB) or _ascuns(cale) or n['size'] > MAX_NOTA_CORP:
                continue
            v = vechi.get(cale)
            if v and v[0] == n['mtime'] and v[1] == n['size']:
                noi[cale] = v
                continue
            try:
                with open(os.path.join(vault, *cale.split('/')), 'rb') as fh:
                    noi[cale] = (n['mtime'], n['size'], fh.read())
            except OSError:
                continue
        c.update(vault=vault, commit=commit, fisiere=noi)
        return {cale: v[2] for cale, v in noi.items()}


def _cod_intreg(low, pos, n):
    """True daca potrivirea `low[pos:pos+n]` e un cod intreg: nu e lipita de litere, cifre sau `_`, nici de un numar cu punct
    (`01.07` nu e in `101.07`, nici in `01.071`, nici in `1.01.07`; `F0780` nu e in `F07801`)."""
    inainte = low[pos - 1] if pos > 0 else None
    dupa = low[pos + n] if pos + n < len(low) else None
    if inainte in _CAR_COD or dupa in _CAR_COD:
        return False
    if inainte == 0x2E and pos >= 2 and low[pos - 2] in _CIFRE:
        return False
    if dupa == 0x2E and pos + n + 1 < len(low) and low[pos + n + 1] in _CIFRE:
        return False
    return True


def _fragment(data, pos):
    """Linia din `data` care contine `pos`, pe un singur rand, de cel mult MAX_FRAGMENT de caractere (o fereastra in jurul potrivirii,
    cu `…` la capete taiate)."""
    ini = data.rfind(b'\n', 0, pos) + 1
    fin = data.find(b'\n', pos)
    fin = len(data) if fin == -1 else fin
    text = data[ini:fin].decode('utf-8', errors='replace').rstrip('\r')
    if len(text.strip()) <= MAX_FRAGMENT:
        return ' '.join(text.split())
    poz = len(data[ini:pos].decode('utf-8', errors='replace'))
    a = max(0, poz - 80)
    b = a + MAX_FRAGMENT - 2
    return ('…' if a > 0 else '') + ' '.join(text[a:b].split()) + ('…' if b < len(text) else '')


def _mentiuni(corp, familie, qn, intoarse, exclus):
    """Cel mult MAX_MENTIUNI locuri din `corp` unde apare `qn` ca cod intreg, fara randurile din `intoarse` ({(cale, linie)}). Ordinea:
    notele familiei, notele celorlalte familii, apoi tabelele generate (fault-codes.md, parameters.md) ale familiei si ale celorlalte,
    in fiecare grup dupa cale si linie; de aceea oprirea la 10 nu taie ce conteaza mai mult."""
    ql = qn.encode('utf-8').lower()
    n = len(ql)
    prefix_fam = _dosare_familie(familie)
    ordine = sorted(corp, key=lambda p: (posixpath.basename(p) in CAI_TABELE, not p.startswith(prefix_fam), p.lower()))
    iesire, vazute = [], set(intoarse)
    for cale in ordine:
        if exclus and exclus(cale):
            continue
        data = corp[cale]
        low = data.lower()
        pos = low.find(ql)
        while pos != -1:
            if _cod_intreg(low, pos, n):
                linie = data.count(b'\n', 0, pos) + 1
                if (cale, linie) not in vazute:
                    vazute.add((cale, linie))
                    iesire.append({'path': cale, 'line': linie, 'snippet': _fragment(data, pos)})
                    if len(iesire) >= MAX_MENTIUNI:
                        return iesire
            pos = low.find(ql, pos + 1)
    return iesire


# ----- rutele

def _filtru_dispozitiv(vault):
    """`exclus(cale)` pentru tokenul de dispozitiv, None pentru sesiune si masina (ele vad tot)."""
    return _filtru_exclus(vault) if _este_dispozitiv() else None


def _familie_ceruta(vault, exclus, note_si_commit):
    """Familia din `?family=`, validata: 400 (lipsa, slug invalid), 403 daca dosarul ei e exclus pentru dispozitiv (inainte de 404, ca la
    `/api/vault/raw`), 404 daca nu exista. Intoarce (slug, proiecte, familii, commit, note)."""
    familie = (request.args.get('family') or '').strip().lower()
    if not familie:
        raise Refuz(400, 'lipseste_family', 'family lipseste')
    if not RE_FAMILIE.match(familie):
        raise Refuz(400, 'family_invalid', 'family: litere mici, cifre si cratime')
    if exclus and _familie_exclusa(exclus, familie):
        raise Refuz(403, 'exclus', 'familia nu se da tokenului de dispozitiv')
    commit, note, _ = note_si_commit
    proiecte, familii = _proiecte_si_familii(vault, commit, note)
    if familie not in familii:
        raise Refuz(404, 'nu_exista', 'familie necunoscuta')
    return familie, proiecte, familii, commit, note


@vault_bp.route('/api/vault/home', methods=['GET'])
@login_required
def vault_home():
    """Pagina de pornire a cititorului: `{commit, projects, families, changes, changes_available}`. `projects` = toate dosarele de
    proiect; `families` = familiile de echipament (`title` = numele din `references/data/familii.json`, altfel null) cu numarul de note, de proiecte si de manuale si tabelele generate pe care le au;
    `changes` = „nou in vault” (cel mult 20, `_schimbari`); `changes_available` e False cand oglinda n-are istoric (depozit
    superficial) si lista nu se poate calcula. Dispozitivul nu vede nicio cale exclusa."""
    try:
        vault = _vault_sau_eroare()
        _maybe_refresh_vault(vault)
        commit, note, fisiere = _arbore(vault)
        proiecte, familii = _proiecte_si_familii(vault, commit, note)
        sig, existente, verificat = _manifest_raw(vault)
        schimbari, disponibila = _schimbari(vault, commit, note)
        nume = _nume_familii(vault, commit)
    except Refuz as e:
        return _refuz(e)
    exclus = _filtru_dispozitiv(vault)
    if exclus:
        proiecte = [p for p in proiecte if not exclus(p['path'])]
        schimbari = [s for s in schimbari if not exclus(s['path'])]
        existente = _manifest_pentru_dispozitiv(vault, exclus, sig, verificat, existente)
    manuale = _manuale_pe_familie(existente)
    proiecte_pe_familie = {}
    for p in proiecte:
        for f in p['families']:
            proiecte_pe_familie[f] = proiecte_pe_familie.get(f, 0) + 1
    lista = []
    for slug in sorted(familii):
        if exclus and _familie_exclusa(exclus, slug):
            continue
        cai = {n['path'] for n in familii[slug]['notes'] if not exclus or not exclus(n['path'])}
        dosare = _dosare_familie(slug)
        lista.append({'family': slug, 'title': nume.get(slug), 'notes': len(cai),
                      'projects': proiecte_pe_familie.get(slug, 0), 'manuals': manuale.get(slug, 0),
                      'has_faults': any(d + 'fault-codes.md' in cai for d in dosare),
                      'has_parameters': any(d + 'parameters.md' in cai for d in dosare)})
    return jsonify({'commit': commit, 'projects': proiecte, 'families': lista, 'changes': schimbari[:MAX_NOU],
                    'changes_available': disponibila})


@vault_bp.route('/api/vault/family', methods=['GET'])
@login_required
def vault_family():
    """O familie de echipament: `{family, title, notes:[{path,title,role,mtime}], projects:[...], manuals:[{path,name,ext,size,pages,doc,
    rev}], tables:{faults:{path,edition,rows}|null, parameters:{...}|null}}`. `notes` dupa cale; `manuals` = tot ce e sub `raw/manuale/<familie>/`
    sau `raw/<familie>/` (recursiv, aceeasi sursa ca `/api/vault/raw`); `rows` = randurile de date ale tabelului."""
    try:
        vault = _vault_sau_eroare()
        exclus = _filtru_dispozitiv(vault)
        _maybe_refresh_vault(vault)
        familie, proiecte, familii, commit, note = _familie_ceruta(vault, exclus, _arbore(vault))
        tabele = _tabele_familie(vault, commit, note, familie)
        nume = _nume_familii(vault, commit)
        sig, existente, verificat = _manifest_raw(vault)
    except Refuz as e:
        return _refuz(e)
    if exclus:
        proiecte = [p for p in proiecte if not exclus(p['path'])]
        existente = _manifest_pentru_dispozitiv(vault, exclus, sig, verificat, existente)
    f = familii[familie]
    notele = [x for x in f['notes'] if not exclus or not exclus(x['path'])]
    manuale = sorted((e for e in existente if e['path'].startswith(_prefixe_familie(familie))), key=lambda e: e['path'].lower())
    return jsonify({
        'family': familie, 'title': nume.get(familie), 'notes': notele,
        'projects': [p for p in proiecte if familie in p['families']],
        'manuals': [{k: e[k] for k in ('path', 'name', 'ext', 'size', 'pages', 'doc', 'rev')} for e in manuale],
        'tables': {cheie: ({'path': t['path'], 'edition': t['edition'], 'stale': t['stale'], 'rows': t['rows']}
                           if t and not (exclus and exclus(t['path'])) else None) for cheie, t in tabele.items()}})


@vault_bp.route('/api/vault/code', methods=['GET'])
@login_required
def vault_code():
    """Un cod dintr-o familie, fara sa descarci tabelul: `{family, q, rows:[...], mentions:[...]}`. `rows` = randurile din fault-codes.md
    si parameters.md ale familiei al caror prim camp e codul (intai potrivirea exacta, fara majuscule si fara spatii, apoi prefixul),
    cel mult 20, cu `line` = linia din fisier; `mentions` = alte locuri din wiki/job unde apare codul ca text intreg, cel mult 10."""
    try:
        vault = _vault_sau_eroare()
        exclus = _filtru_dispozitiv(vault)
        q = (request.args.get('q') or '').strip()
        if not q:
            raise Refuz(400, 'lipseste_q', 'q lipseste')
        qn = re.sub(r'\s+', '', q).lower()
        if len(q) > MAX_COD or len(qn) < MIN_COD or any(ord(ch) < 32 for ch in q):
            raise Refuz(400, 'q_invalid', 'q: %d-%d de caractere, fara caractere de control' % (MIN_COD, MAX_COD))
        _maybe_refresh_vault(vault)
        familie, _, _, commit, note = _familie_ceruta(vault, exclus, _arbore(vault))
        tabele = _tabele_familie(vault, commit, note, familie)
        corp = _corp_job(vault, commit, note)
    except Refuz as e:
        return _refuz(e)
    randuri = _randuri_cod(tabele, qn, exclus)
    mentiuni = _mentiuni(corp, familie, qn, {(r['path'], r['line']) for r in randuri}, exclus)
    return jsonify({'family': familie, 'q': q, 'rows': randuri, 'mentions': mentiuni})


def _intreg_index(nume, implicit, minim, maxim):
    """Un parametru intreg al indexului: doar cifre ASCII (fara semn, spatii, `1_0`), in [minim, maxim]; lipsa = `implicit`. 400 `<nume>_invalid`."""
    if nume not in request.args:
        return implicit
    brut = request.args.get(nume)
    if not re.fullmatch(r'[0-9]{1,8}', brut) or not minim <= int(brut) <= maxim:
        raise Refuz(400, nume + '_invalid', '%s: intreg intre %d si %d' % (nume, minim, maxim))
    return int(brut)


@vault_bp.route('/api/vault/codes', methods=['GET'])
@login_required
def vault_codes():
    """Indexul unui tabel generat, pe pagini, ca lista sa nu fie goala pana scrii un cod: `{family, doc, path, edition, stale, total, cats, cat,
    offset, limit, rows}`. Citeste tabelul parsat o data pe HEAD (ca `/api/vault/code`); nimic nu se descarca si nu se scrie.

    Query: `family` (ca la `/code`), `doc` = `fault-codes` | `parameters` (implicit `fault-codes`), `cat` (un `id` din `cats`; lipsa = tot
    documentul), `offset` (>= 0, implicit 0), `limit` (1-100, implicit 50). Orice alta valoare: 400 `doc_invalid` | `cat_invalid` |
    `offset_invalid` | `limit_invalid`; un parametru prezent dar gol e tot invalid. Familia: 400 `lipseste_family` | `family_invalid`, 403 `exclus`
    (dispozitiv), 404 `nu_exista`; 404 `fara_tabel` cand familia n-are documentul (sau il are pe lista de excluderi a dispozitivului: la fel ca
    la `/api/vault/family`, un fisier exclus nu se deosebeste de unul care lipseste). Fara token: 401.

    Raspuns: `edition`/`stale` = ale tabelului (ca la randurile din `/code`); `cats` = sectiunile H2 cu randuri, in ordinea fisierului,
    `[{id, label, count}]` (`label` = titlul fara numarul din paranteza, `id` = slug stabil al lui), `[]` cand documentul are sub doua sectiuni;
    `total` = randurile documentului, sau ale categoriei `cat`; `cat` = id-ul cerut sau null; `offset`/`limit` = cele aplicate; `rows` = cel mult
    `limit` randuri din `total`, de la `offset`, in ordinea fisierului, NECOMPRIMATE (un cod cu doua randuri apare de doua ori, unul langa altul).
    `offset` peste `total` da `rows: []`, nu eroare.

    Un rand: `{table: 'faults'|'parameters', path, line, code, name, columns, cells}`. `code` = prima celula, `name` = a doua (titlul/descrierea);
    `columns`/`cells` sunt aliniate si au aceleasi nume ca la `/code`, dar fara coloanele lungi (Cauza, Remediu, Aux / detalii): raman codul, numele
    si coloanele scurte ale tabelului (Siemens: Reactie, Confirmare, Pag.; ABB: Pag., Tier; parametri: Acces, Tip, Default, Min, Max, Unit, Pag.,
    plus Hex la Lenze). O celula trece de 120 de caractere doar taiata cu `…` (numele: 200). `line` = linia din fisier (1-based), ca la `/code`;
    textul intreg al randului se cere cu `/code?q=<cod>`."""
    try:
        vault = _vault_sau_eroare()
        exclus = _filtru_dispozitiv(vault)
        doc = 'fault-codes'
        if 'doc' in request.args:
            doc = request.args.get('doc')
            if doc not in DOCURI_INDEX:
                raise Refuz(400, 'doc_invalid', 'doc: fault-codes sau parameters')
        offset = _intreg_index('offset', 0, 0, OFFSET_MAX_INDEX)
        limita = _intreg_index('limit', LIMITA_IMPLICIT_INDEX, 1, LIMITA_MAX_INDEX)
        cat = None
        if 'cat' in request.args:
            cat = request.args.get('cat')
            if not RE_CAT.match(cat):
                raise Refuz(400, 'cat_invalid', 'cat: un id din `cats` (litere mici, cifre si cratime)')
        _maybe_refresh_vault(vault)
        familie, _, _, commit, note = _familie_ceruta(vault, exclus, _arbore(vault))
        tabel = _tabele_familie(vault, commit, note, familie).get(DOCURI_INDEX[doc])
        if not tabel or (exclus and exclus(tabel['path'])):
            raise Refuz(404, 'fara_tabel', 'familia nu are %s' % doc)
        if cat is not None and cat not in tabel['cat_titluri']:
            raise Refuz(400, 'cat_invalid', 'cat: necunoscut in %s; ids in `cats`' % doc)
    except Refuz as e:
        return _refuz(e)
    randuri = tabel['randuri']
    if cat is not None:
        titlu = tabel['cat_titluri'][cat]
        randuri = [r for r in randuri if r[4] == titlu]
    pagina = [_rand_index(DOCURI_INDEX[doc], tabel, r) for r in randuri[offset:offset + limita]]
    return jsonify({'family': familie, 'doc': doc, 'path': tabel['path'], 'edition': tabel['edition'], 'stale': tabel['stale'],
                    'total': len(randuri), 'cats': tabel['cats'], 'cat': cat, 'offset': offset, 'limit': limita, 'rows': pagina})


# --------------------------------------------------------------------------- o singura cautare (V-S)

KINDURI_FIND = ('note', 'code', 'manual')
RANG_FEL = {'code': 0, 'note': 1, 'manual': 2}              # ordinea de afisare in aceeasi situatie fata de proiect: un cod exact bate o nota, nota bate un manual
TABEL_DUPA_NUME = {nume: cheie for cheie, nume in TABELE}
FEREASTRA_VAULTQ_FIND = 100                                 # cate rezultate cere `/find` de la vaultq inainte de filtre si de impartirea pe feluri
NEMANUALE = frozenset(('clienti', 'mail-archive', 'mail-attachments', 'meta', 'ofertare', 'personal', 'pif-dashboard', 'projects', 'team'))
RE_ID_PROIECT = re.compile(r'^[A-Za-z0-9_-]{1,64}$')
RE_DATA_EDITIE = re.compile(r'^\d{4}-\d{2}(-\d{2})?$')
_RE_REV_IN_NUME = re.compile(r'\bRev(?:ision)?\s?[A-Za-z0-9]{1,2}\b', re.IGNORECASE)
_editii_cache = {'vault': None, 'sig': None, 'date': None, 'vechi': None}      # sub `_manifest_lock`


def _cale_raw_manifest(brut):
    """'raw/<cale normalizata>' pentru o cale din manifest (ca in `_citeste_manifest`), sau None."""
    if not isinstance(brut, str):
        return None
    parti = [x for x in brut.replace('\\', '/').split('/') if x]
    return 'raw/' + '/'.join(parti) if parti else None


def _editii_manifest(vault):
    """({'raw/<cale>': 'AAAA-LL[-ZZ]'}, {'raw/<cale>', ...}) din manifest: data editiei si caile pe care o editie mai noua le inlocuieste
    (`supersedes`). Se reciteste cand manifestul isi schimba (mtime, marime); lipsa sau un manifest ilizibil dau ({}, set())."""
    sig, real = _semnatura_manifest(vault)
    if sig is None:
        return {}, frozenset()
    with _manifest_lock:
        c = _editii_cache
        if c['vault'] == vault and c['sig'] == sig:
            return c['date'], c['vechi']
    date, vechi = {}, set()
    try:
        with open(real, 'r', encoding='utf-8', errors='replace') as fh:
            for linie in fh:
                try:
                    r = json.loads(linie)
                except ValueError:
                    continue
                cale = _cale_raw_manifest(r.get('path')) if isinstance(r, dict) else None
                if cale is None:
                    continue
                if isinstance(r.get('date'), str) and RE_DATA_EDITIE.match(r['date']) and cale not in date:
                    date[cale] = r['date']
                if isinstance(r.get('supersedes'), list):
                    vechi.update(x for x in map(_cale_raw_manifest, r['supersedes']) if x)
    except OSError:
        return {}, frozenset()
    vechi = frozenset(vechi)
    with _manifest_lock:
        _editii_cache.update(vault=vault, sig=sig, date=date, vechi=vechi)
    return date, vechi


def _tokeni(text):
    return [t for t in re.split(r'[^a-z0-9]+', _norm_antet(text)) if t]


def _titlu_manual(nume, doc):
    """Titlul unui manual din numele fisierului: fara extensie, `_` ca spatiu, fara numarul documentului si fara `RevX` (ele au campurile lor)."""
    t = posixpath.splitext(nume)[0].replace('_', ' ')
    if doc:
        t = t.replace(doc, ' ')
    t = _RE_REV_IN_NUME.sub(' ', t)
    t = ' '.join(t.split()).strip(' -')
    return t or posixpath.splitext(nume)[0]


def _manuale_gasite(existente, q, nume_fam, familii_proiect, editii, vechi):
    """Manualele (PDF-uri din `raw/manuale/<familie>/` sau `raw/<familie>/`, fara dosarele de clienti, mail si personale) care se potrivesc cu `q`: fiecare cuvant (fara diacritice)
    trebuie sa apara in numele fisierului (cu subdosarele, fara extensie), numarul documentului sau familia (slug si nume afisat); cel putin un cuvant are
    2 caractere. Intoarce [(scor, element)] fara ordine finala; scor pe cuvant = 3 gasit in nume sau document, 2 doar in familie, +1 cand e cuvant intreg."""
    tokeni = _tokeni(q)
    if not any(len(t) >= 2 for t in tokeni):
        return []
    gasite = []
    for e in existente:
        familie, rest = _familie_din_raw(e['path'])
        if e['ext'] != 'pdf' or not familie or familie in NEMANUALE or not RE_FAMILIE.match(familie):
            continue
        titlu_fam = nume_fam.get(familie)
        nume_t = _tokeni(' '.join(rest[:-1] + [posixpath.splitext(rest[-1])[0]]))
        doc_t = _tokeni(e.get('doc') or '')
        fam_t = _tokeni(familie + ' ' + (titlu_fam or ''))
        scor = 0
        for t in tokeni:
            for cuvinte, puncte in ((nume_t, 3), (doc_t, 3), (fam_t, 2)):
                if any(t in c for c in cuvinte):
                    scor += puncte + (1 if t in cuvinte else 0)
                    break
            else:
                scor = 0
                break
        if not scor:
            continue
        gasite.append((scor, {
            'kind': 'manual', 'path': e['path'], 'title': _titlu_manual(e['name'], e.get('doc')), 'family': familie, 'family_title': titlu_fam,
            'doc': e.get('doc'), 'edition': e.get('rev'), 'date': editii.get(e['path']), 'pages': e.get('pages'),
            'current': e['path'] not in vechi, 'in_project': familie in familii_proiect}))
    return gasite


def _proiect_cerut():
    """`?project=`: calea README-ului unui proiect (sau a dosarului lui), ori `dashboard_id`. None cand lipseste; 400 `project_invalid` cand arata gresit."""
    brut = request.args.get('project')
    if brut is None:
        return None
    brut = brut.strip()
    if '/' in brut or '\\' in brut:
        cale = _cale_din_rezultat(brut)
        if cale is None or len(cale) > MAX_CALE or _ascuns(cale):
            raise Refuz(400, 'project_invalid', 'project: calea README-ului unui proiect sau dashboard_id')
        return ('cale', cale.rstrip('/'))
    if not RE_ID_PROIECT.match(brut):
        raise Refuz(400, 'project_invalid', 'project: calea README-ului unui proiect sau dashboard_id')
    return ('id', brut)


def _gaseste_proiect(proiecte, cerut):
    if cerut is None:
        return None
    gen, valoare = cerut
    for p in proiecte:
        if gen == 'id' and p['dashboard_id'] == valoare:
            return p
        if gen == 'cale' and valoare in (p['path'], posixpath.dirname(p['path'])):
            return p
    return None


def _feluri_cerute():
    """`?kinds=note,code,manual` (lipsa = toate trei); alt fel sau gol: 400 `kinds_invalid`."""
    if 'kinds' not in request.args:
        return KINDURI_FIND
    cerute = [k.strip() for k in request.args.get('kinds', '').split(',')]
    if not cerute or any(k not in KINDURI_FIND for k in cerute):
        raise Refuz(400, 'kinds_invalid', 'kinds: una sau mai multe dintre %s, separate prin virgula' % ', '.join(KINDURI_FIND))
    return tuple(k for k in KINDURI_FIND if k in cerute)


def _familie_din_cale(cale, familii):
    """Familia unei note `wiki/job/echipamente/<familie>/...` sau `wiki/job/<familie>/...` (doar familiile cunoscute), altfel None."""
    familie = _familie_din_job(cale)[0]
    return familie if familie in familii else None


def _index_tabel(cache, vault, commit, note, familie, cheie):
    """(tabel, {linie: rand}, {cod in litere mici: numar de randuri}) pentru tabelul `cheie` al familiei, sau None; tinut pe durata cererii."""
    k = (familie, cheie)
    if k not in cache:
        t = _tabele_familie(vault, commit, note, familie).get(cheie)
        if t is None:
            cache[k] = None
        else:
            dupa_linie, numar = {}, {}
            for r in t['randuri']:
                dupa_linie[r[0]] = r
                numar[r[2][0].lower()] = numar.get(r[2][0].lower(), 0) + 1
            cache[k] = (t, dupa_linie, numar)
    return cache[k]


def _coduri_gasite(vault, commit, note, hituri_cod, proiect, nume_fam, exclus, n, familii):
    """Rezultatele de fel `code`: randurile din `fault-codes.md` / `parameters.md` ale hit-urilor vaultq (un cod cu mai multe randuri in acelasi tabel
    iese o data, cu `entries`), iar cu proiect, intai potrivirea exacta sau pe prefix in tabelele familiilor lui (un singur cuvant, 2-40 de caractere).
    Intoarce cel mult `n` elemente, cele din proiect intai."""
    tab = {}
    iesire, vazute = [], set()
    familii_proiect = set(proiect['families']) if proiect else set()

    def adauga(familie, cheie, linie, cod_implicit):
        idx = _index_tabel(tab, vault, commit, note, familie, cheie)
        rand = idx[1].get(linie) if idx else None
        cod = rand[2][0] if rand else cod_implicit
        grup = (familie, cheie, cod.lower())
        if not cod or grup in vazute:
            return
        vazute.add(grup)
        iesire.append({
            'kind': 'code', 'path': idx[0]['path'] if idx else familii.get(familie, {}).get('dir', DIR_ECHIPAMENTE + familie + '/')
            + dict(TABELE)[cheie], 'line': linie, 'family': familie,
            'family_title': nume_fam.get(familie), 'doc': 'fault-codes' if cheie == 'faults' else 'parameters', 'table': cheie, 'code': cod,
            'name': rand[2][1] if rand and len(rand[2]) > 1 else '', 'entries': idx[2].get(cod.lower(), 1) if idx else 1,
            'edition': idx[0]['edition'] if idx else None, 'stale': idx[0]['stale'] if idx else None, 'in_project': familie in familii_proiect})

    qn = re.sub(r'\s+', '', request.args.get('q', '')).lower()
    if proiect and len(request.args.get('q', '').split()) == 1 and MIN_COD <= len(qn) <= MAX_COD:
        for familie in proiect['families']:
            if familie not in familii or (exclus and _familie_exclusa(exclus, familie)):
                continue
            for r in _randuri_cod(_tabele_familie(vault, commit, note, familie), qn, exclus):
                adauga(familie, r['table'], r['line'], r['code'])
    for h in sorted(hituri_cod, key=lambda h: h['family'] not in familii_proiect):
        if len(iesire) >= n:
            break
        adauga(h['family'], h['table'], h['line'], h['title'].split(' › ')[-1].strip())
    iesire.sort(key=lambda x: not x['in_project'])
    return iesire[:n]


@vault_bp.route('/api/vault/find', methods=['GET'])
@login_required
def vault_find():
    """O singura cautare pentru note, coduri si manuale (V-S din decizia 2026-12-11-vault-integrat): `{query, project, counts, results}`.

    Query: `q` (obligatoriu, <= 200), `n` (1-25, implicit 8: cel mult atatea rezultate PE FEL), `kinds` (`note,code,manual`; implicit toate trei),
    `project` (optional: calea README-ului unui proiect sau a dosarului lui, ori `dashboard_id`).

    `results` = lista plata; fiecare element are `kind` (`note` | `code` | `manual`) si `in_project`. Ordinea: cele din proiect intai, apoi cod, nota, manual;
    in fiecare grup, ordinea motorului (note, coduri: bm25 din vaultq) sau a scorului (manuale: nume, document, familie; editia curenta inaintea celei inlocuite).
    `note`: {path, line, title, snippet, zone, family}; `code`: {path, line, family, family_title, doc, table, code, name, entries, edition, stale};
    `manual`: {path, title, family, family_title, doc, edition, date, pages, current}. `project` = {path, title, families} cand proiectul cerut exista
    (si dispozitivul il poate vedea), altfel null (cautarea merge fara context). `counts` = cate rezultate de fiecare fel s-au intors.
    In proiect = nota din dosarul proiectului sau din dosarul unei familii a lui; codul si manualul unei familii a lui."""
    try:
        vault = _vault_sau_eroare()
        q = _interogare()
        n = _intreg(request.args.get('n'), 8, 1, 25, 'n')
        feluri = _feluri_cerute()
        cerut = _proiect_cerut()
        exclus = _filtru_dispozitiv(vault)
        _maybe_refresh_vault(vault)
        commit, note, _ = _arbore(vault)
        proiecte, familii = _proiecte_si_familii(vault, commit, note)
        nume_fam = _nume_familii(vault, commit)
        if exclus:
            proiecte = [p for p in proiecte if not exclus(p['path'])]
        proiect = _gaseste_proiect(proiecte, cerut)
        familii_proiect = set(proiect['families']) if proiect else set()
        dosar_proiect = posixpath.dirname(proiect['path']) + '/' if proiect else None
        rezultate = []
        if 'note' in feluri or 'code' in feluri:
            hituri = _cauta_vaultq(vault, q, None, FEREASTRA_VAULTQ_FIND, FEREASTRA_VAULTQ_FIND, exclus)
            note_h, cod_h = [], []
            for h in hituri:
                familie = _familie_din_cale(h['path'], familii)
                nume = posixpath.basename(h['path'])
                if familie and nume in CAI_TABELE and h['path'] in [d + nume for d in _dosare_familie(familie)]:
                    cod_h.append({**h, 'family': familie, 'table': TABEL_DUPA_NUME[nume]})
                else:
                    note_h.append({**h, 'family': familie})
            if 'note' in feluri:
                elemente = [{'kind': 'note', **h, 'in_project': bool(proiect) and (h['path'].startswith(dosar_proiect) or h['family'] in familii_proiect)}
                            for h in note_h]
                elemente.sort(key=lambda x: not x['in_project'])
                rezultate += elemente[:n]
            if 'code' in feluri:
                rezultate += _coduri_gasite(vault, commit, note, cod_h, proiect, nume_fam, exclus, n, familii)
        if 'manual' in feluri:
            sig, existente, verificat = _manifest_raw(vault)
            if exclus:
                existente = _manifest_pentru_dispozitiv(vault, exclus, sig, verificat, existente)
            editii, vechi = _editii_manifest(vault)
            gasite = _manuale_gasite(existente, q, nume_fam, familii_proiect, editii, vechi)
            gasite.sort(key=lambda g: (not g[1]['in_project'], -g[0], not g[1]['current'], g[1]['path'].lower()))
            rezultate += [g[1] for g in gasite[:n]]
    except Refuz as e:
        return _refuz(e)
    rezultate.sort(key=lambda x: (not x['in_project'], RANG_FEL[x['kind']]))
    return jsonify({
        'query': q,
        'project': {'path': proiect['path'], 'title': proiect['title'], 'families': proiect['families']} if proiect else None,
        'counts': {k: sum(1 for x in rezultate if x['kind'] == k) for k in KINDURI_FIND},
        'results': rezultate})


# --------------------------------------------------------------------------- „Recent” pe server

CHEIE_RECENT = 'vault_recent'          # in `app_settings` (tabela exista; fara schema noua si fara migrare): JSON, o lista de intrari
MAX_RECENT = 20                        # cate intrari se tin
MAX_RECENT_PRIMITE = 100               # cate intrari accepta un PUT (clientul trimite cel mult 20)
MAX_CORP_RECENT = 200 * 1024           # marimea corpului unui PUT
MAX_PAGINA = 1000000
AN_MIN = 2000


def _iso_utc(valoare):
    """Un text ISO 8601 ca datetime UTC (fara fus orar = UTC); ValueError daca nu e. Accepta `Z` si pe Python < 3.11."""
    if not isinstance(valoare, str) or not 10 <= len(valoare.strip()) <= 40:
        raise ValueError('at')
    text = valoare.strip()
    if text[-1] in 'zZ':
        text = text[:-1] + '+00:00'
    dt = datetime.fromisoformat(text)
    dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    if dt.year < AN_MIN:
        raise ValueError('at')
    return dt


def _iso_text(dt):
    """Forma tinuta: `2026-12-07T10:20:30.123Z`, de lungime fixa, deci ordinea textelor e ordinea timpului."""
    return dt.strftime('%Y-%m-%dT%H:%M:%S') + '.%03dZ' % (dt.microsecond // 1000)


def _item_recent(brut, nr):
    """O intrare primita, curata ({path,title,page,pages,at}), sau Refuz 400 `item_invalid`. Campurile necunoscute se ignora."""
    def invalid(motiv):
        return Refuz(400, 'item_invalid', 'items[%d]: %s' % (nr, motiv))
    if not isinstance(brut, dict):
        raise invalid('trebuie sa fie un obiect')
    try:
        cale = _normalizeaza(brut.get('path'))
    except Refuz:
        raise invalid('path invalid (relativ la vault, fara `..`, fara componente ascunse)') from None
    titlu = brut.get('title')
    if not isinstance(titlu, str) or len(titlu) > 200 or any(ord(ch) < 32 for ch in titlu):
        raise invalid('title: text de cel mult 200 de caractere, fara caractere de control')
    pagini = {}
    for camp in ('page', 'pages'):
        v = brut.get(camp)
        if v is not None and (type(v) is not int or not 1 <= v <= MAX_PAGINA):
            raise invalid('%s: intreg pozitiv sau null' % camp)
        pagini[camp] = v
    try:
        la = _iso_utc(brut.get('at'))
    except (ValueError, OverflowError):
        raise invalid('at: data ISO 8601') from None
    if la > datetime.now(timezone.utc) + timedelta(days=1):
        raise invalid('at: in viitor')
    return {'path': cale, 'title': titlu.strip(), 'page': pagini['page'], 'pages': pagini['pages'], 'at': _iso_text(la)}


def _recent_stocat(valoare):
    """Lista tinuta, din textul din `app_settings`; ce nu se poate citi sau nu mai trece de validare se ignora (nu strica cererea)."""
    try:
        brut = json.loads(valoare) if valoare else []
    except ValueError:
        logger.warning('vault: %s din app_settings nu e JSON; se ignora', CHEIE_RECENT)
        return []
    if not isinstance(brut, list):
        return []
    lista = []
    for i, e in enumerate(brut):
        try:
            lista.append(_item_recent(e, i))
        except Refuz:
            continue
    return lista


def _uneste_recent(tinute, primite):
    """Uniunea: pe aceeasi cale ramane intrarea cu `at` mai nou (la egalitate, cea primita), apoi `at` descrescator (la egalitate, dupa
    cale), taiata la MAX_RECENT. Aceeasi lista trimisa a doua oara da aceeasi stare."""
    pe_cale = {}
    for e in list(tinute) + list(primite):
        v = pe_cale.get(e['path'])
        if v is None or e['at'] >= v['at']:
            pe_cale[e['path']] = e
    lista = sorted(pe_cale.values(), key=lambda e: e['path'])
    lista.sort(key=lambda e: e['at'], reverse=True)
    return lista[:MAX_RECENT]


def _recent_pentru_cerere(lista):
    """Lista fara intrarile pe care tokenul de dispozitiv nu are voie sa le vada (cale reala, ca la `/api/vault/search`)."""
    if not _este_dispozitiv():
        return lista
    vault = _obsidian_vault()
    if not vault:
        return []
    exclus = _filtru_exclus(vault)
    return [e for e in lista if not _exclus_real(vault, exclus, e['path'])]


@vault_bp.route('/api/vault/recent', methods=['GET'])
@login_required
def vault_recent_get():
    """`{items:[{path,title,page,pages,at}]}`, cele mai noi intai, cel mult 20; dispozitivul nu primeste caile excluse."""
    try:
        stocat = get_app_setting(CHEIE_RECENT)
    except sqlite3.Error:
        logger.exception('vault: %s nu se poate citi', CHEIE_RECENT)
        return _eroare(500, 'baza', 'Baza de date nu raspunde')
    return jsonify({'items': _recent_pentru_cerere(_recent_stocat(stocat))})


@vault_bp.route('/api/vault/recent', methods=['PUT'])
@login_required
def vault_recent_put():
    """`PUT {items:[{path,title,page,pages,at}]}`: uneste lista primita cu cea tinuta (`_uneste_recent`) si intoarce lista rezultata, ca la
    GET. Citirea, unirea si scrierea sunt intr-o tranzactie (BEGIN IMMEDIATE): doua telefoane nu-si pierd intrarile. Aceeasi cerere de doua
    ori da aceeasi stare. 400 la o intrare invalida (nimic nu se scrie), 413 la un corp prea mare, 503 daca baza e ocupata."""
    if request.content_length is not None and request.content_length > MAX_CORP_RECENT:
        return _eroare(413, 'corp_prea_mare', 'corpul depaseste %d KB' % (MAX_CORP_RECENT // 1024))
    date = request.get_json(silent=True)
    if not isinstance(date, dict) or not isinstance(date.get('items'), list):
        return _eroare(400, 'corp_invalid', 'corpul trebuie sa fie {"items": [...]}')
    if len(date['items']) > MAX_RECENT_PRIMITE:
        return _eroare(400, 'prea_multe', 'cel mult %d de intrari' % MAX_RECENT_PRIMITE)
    try:
        primite = [_item_recent(e, i) for i, e in enumerate(date['items'])]
    except Refuz as e:
        return _refuz(e)
    conn = get_db()
    try:
        conn.execute('BEGIN IMMEDIATE')
        rand = conn.execute('SELECT value FROM app_settings WHERE key = ?', (CHEIE_RECENT,)).fetchone()
        unite = _uneste_recent(_recent_stocat(rand['value'] if rand else None), primite)
        conn.execute(
            'INSERT INTO app_settings (key, value, updated_at) VALUES (?, ?, ?) '
            'ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at',
            (CHEIE_RECENT, json.dumps(unite, ensure_ascii=False), datetime.now().isoformat()))
        conn.commit()
    except sqlite3.OperationalError:
        conn.rollback()
        logger.warning('vault: %s: baza ocupata', CHEIE_RECENT)
        return _eroare(503, 'ocupat', 'Baza de date e ocupata, reincearca')
    except sqlite3.Error:
        conn.rollback()
        logger.exception('vault: %s nu s-a putut scrie', CHEIE_RECENT)
        return _eroare(500, 'baza', 'Baza de date nu raspunde')
    finally:
        conn.close()
    return jsonify({'items': _recent_pentru_cerere(unite)})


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
# Ultima incercare, doar la foile OOXML: o copie fara formatarea conditionata (`<conditionalFormatting>` si varianta x14 din
# extLst), exportata cu acelasi filtru. Montaj_GSM3_26_230.xlsx, in forma din 2026-12-08 (4 foi), moare (134) si pe ruta .ods;
# fara formatarea conditionata iese (4 pagini). LibreOffice 26.2.5 si 26.8.3 mor la fel (E-541), deci nu ajuta o versiune noua.
# Se pierd doar culorile conditionate; valorile raman.
EXT_FARA_FC = frozenset({'xlsx', 'xlsm'})
MAX_DESPACHETAT_FC = 200 * 1024 * 1024   # suma membrilor despachetati; peste ea copia nu se mai face (zip bomb)
# Elementul cu orice prefix (`conditionalFormatting`, `x:conditionalFormatting`, `x14:conditionalFormattings`), gol (`<.../>`) sau
# cu continut pana la inchiderea cu acelasi nume; forma goala nu inghite XML-ul de dupa ea.
_RE_FC = re.compile(rb'<((?:[\w.-]+:)?conditionalFormattings?)\b(?:[^>]*/>|[^>]*(?<!/)>.*?</\1\s*>)', re.S)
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


def _copie_fara_fc(sursa, destinatie):
    """Scrie in `destinatie` foaia OOXML `sursa` fara formatarea conditionata din foi (`EXT_FARA_FC`). True daca a scos ceva;
    False daca nu era nimic de scos, zip-ul nu se citeste sau despachetat trece de MAX_DESPACHETAT_FC (atunci `destinatie` nu ramane).
    Membrii se copiaza pe rand, deci in memorie sta un singur membru odata."""
    scos = False
    try:
        with zipfile.ZipFile(sursa) as zin:
            membri = zin.infolist()
            if sum(m.file_size for m in membri) > MAX_DESPACHETAT_FC:
                return False
            with zipfile.ZipFile(destinatie, 'w', zipfile.ZIP_DEFLATED) as zout:
                for m in membri:
                    date = zin.read(m)
                    if m.filename.startswith('xl/worksheets/') and m.filename.endswith('.xml'):
                        nou = _RE_FC.sub(b'', date)
                        scos = scos or nou != date
                        date = nou
                    zout.writestr(m, date)
    except Exception:                    # orice zip stricat (BadZipFile, zlib.error, EOFError, criptat...): fara ultima incercare, 502
        scos = False
    if not scos:
        try:
            os.remove(destinatie)
        except OSError:
            pass
    return scos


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
                if not ok and fisier.ext in EXT_FARA_FC:
                    fara_fc = os.path.join(lucru, 'fara-fc')                 # alt dosar, acelasi nume: PDF-ul iese tot in.pdf
                    os.makedirs(fara_fc)
                    intrare_fara_fc = os.path.join(fara_fc, 'in.' + fisier.ext)
                    if _copie_fara_fc(intrare, intrare_fara_fc):
                        logger.warning('vault: si ruta ODF a esuat (cod %s); reiau fara formatarea conditionata', cod)
                        if os.path.exists(iesire):
                            os.remove(iesire)
                        ok, cod, err = in_pdf(intrare_fara_fc)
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
