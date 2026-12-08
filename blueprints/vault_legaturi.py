# Legaturile dintre notele vault-ului: ce leaga o nota (extragerea) si unde duce o legatura (rezolvarea). Functii pure, fara Flask si
# fara disc; `blueprints/vault.py` le foloseste pentru `GET /api/vault/backlinks`.
#
# Regulile de rezolvare sunt PORTUL celor din Torqa (`resolvePifVaultHref` din `pif-vault-path.util.ts` pentru `[x](cale.md)` si
# `findPifVaultNote` din `pif-vault.util.ts` pentru `[[nota]]`): ce arata cititorul din aplicatie ca legatura spre o nota e exact ce
# numara aici ca legatura spre ea. Serverul nu avea un rezolvator de `[[nota]]` (`GET /api/vault/link` primeste doar o cale); daca se
# schimba regulile in Torqa, se schimba si aici, iar `teste/test_vault_legaturi.py` pazeste cazurile.

import posixpath
import re
from urllib.parse import unquote

# `[x](cale)`, `![x](cale)`, cu destinatia intre `<...>` sau fara spatii; titlul optional ("...") nu intra in destinatie.
_RE_MD = re.compile(r'\]\(\s*(<[^>\n]*>|[^\s)]+)')
# `[ref]: cale` (definitia unei legaturi de referinta)
_RE_DEF = re.compile(r'^ {0,3}\[[^\]\n]+\]:\s*(<[^>\n]*>|\S+)', re.M)
# ca in `linkPifVaultWikilinks`: `[[tinta]]`, `[[tinta|text]]`, `![[tinta]]`
_RE_WIKI = re.compile(r'!?\[\[([^\]\n|]+)(?:\|[^\]\n]*)?\]\]')
_RE_SCHEMA = re.compile(r'^[A-Za-z][A-Za-z0-9+.\-]*:')
_RE_COD_INLINE = re.compile(r'(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)')
_RE_GARD = re.compile(r'^ {0,3}(`{3,}|~{3,})')
# `[[manual.pdf]]` numeste un fisier, nu o nota: un titlu care s-ar potrivi din intamplare nu face o legatura
EXT_FISIERE = frozenset(('pdf', 'png', 'jpg', 'jpeg', 'gif', 'webp', 'svg', 'doc', 'docx', 'xls', 'xlsx', 'xlsm', 'ppt', 'pptx',
                         'odt', 'ods', 'odp', 'rtf', 'csv', 'txt', 'json'))


def fara_cod(text):
    """Textul fara blocurile de cod (``` sau ~~~, nesfarsit daca nu se inchide) si fara codul inline: o nota care DOCUMENTEAZA
    sintaxa `[[x]]` nu leaga spre x, iar in aplicatie acolo nu e legatura."""
    linii, gard = [], None
    for linie in text.split('\n'):
        m = _RE_GARD.match(linie)
        if gard is None:
            if m:
                gard = m[1]
                continue
            linii.append(_RE_COD_INLINE.sub(' ', linie) if '`' in linie else linie)
        elif m and m[1][0] == gard[0] and len(m[1]) >= len(gard) and not linie.strip().strip(gard[0]):
            gard = None
    return '\n'.join(linii)


def extrage(text):
    """(hrefuri, tinte) din textul unei note: `hrefuri` = destinatiile legaturilor markdown (cele interne, nerezolvate), `tinte` =
    ce numesc `[[...]]` (nerezolvat, cu `#...` daca are). Fara duplicate, in ordinea aparitiei."""
    if '](' not in text and '[[' not in text and ']:' not in text:
        return (), ()
    text = fara_cod(text)
    hrefuri, tinte = {}, {}
    for rx in (_RE_MD, _RE_DEF):
        for m in rx.finditer(text):
            h = m[1]
            if h.startswith('<') and h.endswith('>'):
                h = h[1:-1]
            h = h.strip()
            if h and not h.startswith(('#', '//')) and not _RE_SCHEMA.match(h):
                hrefuri[h] = None
    for m in _RE_WIKI.finditer(text):
        t = m[1].strip()
        ext = posixpath.splitext(re.split(r'[#^]', t, maxsplit=1)[0].strip())[1].lower().lstrip('.')
        if t and ext not in EXT_FISIERE:
            tinte[t] = None
    return tuple(hrefuri), tuple(tinte)


def _decodeaza(valoare):
    try:
        return unquote(valoare, errors='strict')
    except UnicodeDecodeError:
        return valoare


def rezolva_href(baza, href):
    """Calea (de la radacina vault-ului) a unei legaturi markdown scrisa in nota `baza`, sau None (iese din vault, goala). Portul lui
    `resolvePifVaultHref`: fara `#...` si `?...`, decodata, `/` in fata = de la radacina, `.` si `..` aplicate."""
    brut = href.strip()
    diez = brut.find('#')
    fara_fragment = brut[:diez] if diez >= 0 else brut
    semn = fara_fragment.find('?')
    tinta = _decodeaza(fara_fragment[:semn] if semn >= 0 else fara_fragment)
    if not tinta:
        return None
    parti = [] if tinta.startswith('/') else baza.split('/')[:-1]
    for parte in tinta.split('/'):
        if parte in ('', '.'):
            continue
        if parte == '..':
            if not parti:
                return None
            parti.pop()
        else:
            parti.append(parte)
    return '/'.join(parti) or None


def _normalizeaza_tinta(tinta):
    t = re.split(r'[#^]', tinta, maxsplit=1)[0].strip().replace('\\', '/')
    return re.sub(r'\.md$', '', t, flags=re.I).lower()


def _comuna(a, b):
    """Cate foldere de la radacina au in comun doua cai (`sharedFolders`)."""
    da, db = a.split('/')[:-1], b.split('/')[:-1]
    n = 0
    while n < len(da) and n < len(db) and da[n] == db[n]:
        n += 1
    return n


class Rezolvator:
    """`[[tinta]]` -> nota, pe lista de note data (`{path, title}`, in ordinea arborelui). Portul lui `findPifVaultNote`: intai calea intreaga
    (fara `.md`), apoi numele (sufix de cale la hotar de folder; la mai multe, nota cea mai apropiata de `de_la`, apoi calea cea mai scurta),
    apoi titlul. Fara majuscule. Indexul se construieste o data pe lista, nu pe fiecare tinta."""

    def __init__(self, note):
        self.cale, self.sufix, self.titlu = {}, {}, {}
        for n in note:
            gol = re.sub(r'\.md$', '', n['path'], flags=re.I).lower()
            self.cale.setdefault(gol, n['path'])
            parti = gol.split('/')
            for i in range(1, len(parti)):
                self.sufix.setdefault('/'.join(parti[i:]), []).append(n['path'])
            self.titlu.setdefault(str(n['title']).lower(), n['path'])

    def rezolva(self, tinta, de_la=''):
        dorit = _normalizeaza_tinta(tinta)
        if not dorit:
            return None
        gasit = self.cale.get(dorit)
        if gasit:
            return gasit
        candidate = self.sufix.get(dorit)
        if candidate:
            return min(candidate, key=lambda c: (-_comuna(c, de_la), len(c)))
        return self.titlu.get(dorit)
