# Liniile de jurnal ale unui job sau ale unei verificari, curatate inainte sa fie stocate sau servite.
# Le folosesc `blueprints/sistem.py` (joburile programate, `joburi[].jurnal`, v1.5) si `blueprints/asistent.py`
# (verificarile picate din veghe, `veghe.picate[].jurnal`). Fara rute, fara I/O: functii pure.
#
# De ce curatam aici: jurnalul vine de la o masina si e text liber (ce a scris un script pe stdout). Poate avea
# un token, o parola sau un cod ANSI. Serverul nu are cum sti ce e secret, deci arunca orice linie care ARATA a secret
# (mai bine una in plus ascunsa decat un token afisat in Torqa) si taie liniile lungi.

import re

MAX_LINII = 60                    # ultimele 60 de randuri ale ultimei rulari
MAX_LINIE = 240                   # caractere pe rand; mai lung se taie cu „…”
LINIE_ASCUNSA = '[line hidden: looks like a secret]'

_RE_ANSI = re.compile(r'\x1b\[[0-9;?]*[ -/]*[@-~]')
_RE_CONTROL = re.compile(r'[\x00-\x08\x0b-\x1f\x7f]')

# Ce arata a secret: cuvinte (token, bearer, password, secret, credential, authorization, api key, private key), orice
# `...KEY=`, `PIN=`/`..._PIN:`, si formele cunoscute ale tokenurilor (GitHub, sk-, AWS, Slack, JWT).
_RE_SECRET = re.compile(r'''
    token | bearer | passw(?:or)?d | secret | credential | authorization | api[_-]?key | private[_ -]?key
    | [a-z0-9_]*key\s*[=:]
    | (?:^|[^a-z])pin\s*[=:]
    | \bgh[pousr]_[a-z0-9]{20,} | github_pat_ | \bsk-[a-z0-9_-]{16,} | \bakia[0-9a-z]{16}\b | \bxox[abprs]-
    | eyj[a-z0-9_-]{8,}\.[a-z0-9_-]{8,}\.
''', re.IGNORECASE | re.VERBOSE)


def e_secret(linie):
    return _RE_SECRET.search(linie) is not None


def curata_linie(linie):
    """O linie de jurnal -> text curat: fara coduri ANSI si caractere de control, fara spatii la capete, cel mult MAX_LINIE
    caractere; o linie care arata a secret devine LINIE_ASCUNSA. Gol ramane gol."""
    s = _RE_ANSI.sub('', linie).replace('\t', ' ')
    s = _RE_CONTROL.sub('', s).strip()
    if not s:
        return ''
    if e_secret(s):
        return LINIE_ASCUNSA
    return s if len(s) <= MAX_LINIE else s[:MAX_LINIE - 1] + '…'


def curata(linii):
    """Lista de linii (text) -> ultimele MAX_LINII linii nevide, curatate. Idempotenta: curata(curata(x)) == curata(x)."""
    iesire = [c for c in (curata_linie(x) for x in linii) if c]
    return iesire[-MAX_LINII:]
