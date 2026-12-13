# Verificarea unei surse inainte sa intre in editia zilei (Torqa › News › Sources, 2026-12-13).
#
#   POST /api/stiri/surse/verifica   {tip: rss|site|reddit, valoare}  ->  200 {rezultat, nume, articole, cel_mai_nou, feed, eroare}
#
# `rezultat`: `feed` (un RSS sau Atom care se citeste), `pagina` (HTML; `feed` = adresa feed-ului pe care o numeste pagina, sau null),
# `nu_raspunde` (eroare de retea, timp depasit, HTTP >= 400; `eroare` spune ce), `reddit` (numele e valid; serverul nu citeste Reddit
# de aici, il citeste browserul comun la rulare). Nimic nu se scrie: Torqa adauga sursa cu `PUT /api/stiri/sabloane/<id>` dupa raspuns.
#
# Garda de adrese: doar http(s), doar gazde care se rezolva numai la adrese publice (`ipaddress.is_global`), verificata la fiecare
# redirectare (cel mult 3); 10 s pe cerere, cel mult 2 MB cititi. Ramane deschisa o fereastra DNS-rebinding intre rezolvare si conectare
# (urllib rezolva din nou); ruta cere login, iar singurul utilizator e Ion.

import ipaddress
import logging
import re
import socket
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import timezone
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from flask import Blueprint, jsonify

from blueprints.stiri import EroareCorp, RE_SUBREDDIT, _eroare, _obiect_cu, _text, _url
from utils import get_json_or_400, login_required

logger = logging.getLogger('pif_dashboard')

stiri_surse_bp = Blueprint('stiri_surse', __name__)

TIMP_S = 10
CITIRE_MAX = 2 * 1024 * 1024
REDIRECTARI_MAX = 3
NUME_MAX = 80
UA = 'Mozilla/5.0 (compatible; pif-dashboard stiri-verifica)'


class Refuz(Exception):
    """Adresa nu se deschide (garda, retea, HTTP): mesajul ajunge in `eroare`."""


def gazda_publica(gazda, rezolva=socket.getaddrinfo):
    """True daca `gazda` se rezolva si TOATE adresele ei sunt publice."""
    try:
        adrese = {i[4][0] for i in rezolva(gazda, None)}
    except (socket.gaierror, UnicodeError, OSError):
        raise Refuz('gazda nu se rezolva') from None
    if not adrese:
        raise Refuz('gazda nu se rezolva')
    return all(ipaddress.ip_address(a.split('%')[0]).is_global for a in adrese)


class _FaraRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def descarca(url, rezolva=socket.getaddrinfo, deschide=None):
    """(url final, content-type, octeti); fiecare pas prin garda. `deschide` se inlocuieste in teste."""
    deschide = deschide or urllib.request.build_opener(_FaraRedirect).open
    for _ in range(REDIRECTARI_MAX + 1):
        p = urlsplit(url)
        if p.scheme not in ('http', 'https') or not p.hostname:
            raise Refuz('adresa nu e http(s)')
        if not gazda_publica(p.hostname, rezolva):
            raise Refuz('adresa duce intr-o retea privata')
        cerere = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': '*/*'})
        try:
            r = deschide(cerere, timeout=TIMP_S)
        except urllib.error.HTTPError as e:
            if e.code in (301, 302, 303, 307, 308) and e.headers.get('Location'):
                url = urljoin(url, e.headers['Location'])
                continue
            raise Refuz('HTTP %d' % e.code) from None
        except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as e:
            motiv = getattr(e, 'reason', e)
            raise Refuz('nu raspunde (%s)' % (motiv if isinstance(motiv, str) else type(motiv).__name__)) from None
        with r:
            corp = r.read(CITIRE_MAX + 1)
            return r.geturl() or url, (r.headers.get('Content-Type') or '').lower(), corp[:CITIRE_MAX]
    raise Refuz('prea multe redirectari')


def _local(tag):
    return tag.rsplit('}', 1)[-1].lower() if isinstance(tag, str) else ''


def _data(text):
    if not text:
        return None
    text = text.strip()
    try:
        d = parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError):
        d = None
    if d is None:
        from datetime import datetime
        try:
            d = datetime.fromisoformat(text.replace('Z', '+00:00'))
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)


def citeste_feed(corp):
    """Octetii unui RSS / Atom / RDF -> {nume, articole, cel_mai_nou} sau None daca nu e feed."""
    inceput = corp[:2048].lstrip().lower()
    if not (inceput.startswith(b'<?xml') or b'<rss' in inceput or b'<feed' in inceput or b'<rdf' in inceput):
        return None
    try:
        rad = ET.fromstring(corp)
    except ET.ParseError:
        return None
    if _local(rad.tag) not in ('rss', 'feed', 'rdf'):
        return None
    nume, articole, date = None, 0, []
    canal = next((c for c in rad if _local(c.tag) == 'channel'), rad)
    for c in canal:
        if _local(c.tag) == 'title' and nume is None:
            nume = (c.text or '').strip() or None
    for el in rad.iter():
        if _local(el.tag) in ('item', 'entry'):
            articole += 1
            for c in el:
                if _local(c.tag) in ('pubdate', 'published', 'updated', 'date'):
                    d = _data(c.text)
                    if d:
                        date.append(d)
                        break
    return {'nume': nume, 'articole': articole,
            'cel_mai_nou': max(date).strftime('%Y-%m-%dT%H:%M:%SZ') if date else None}


class _Pagina(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.titlu, self.adresa_feed, self._in_titlu = '', None, False

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or '') for k, v in attrs}
        if tag == 'title':
            self._in_titlu = True
        elif (tag == 'link' and self.adresa_feed is None and 'alternate' in a.get('rel', '').lower()
              and re.search(r'(rss|atom)\+xml', a.get('type', '').lower()) and a.get('href')):
            self.adresa_feed = a['href']

    def handle_endtag(self, tag):
        if tag == 'title':
            self._in_titlu = False

    def handle_data(self, data):
        if self._in_titlu and len(self.titlu) < 300:
            self.titlu += data


def citeste_pagina(corp, url):
    p = _Pagina()
    try:
        p.feed(corp.decode('utf-8', errors='replace'))
    except Exception:          # HTML stricat: ce s-a citit pana acolo ramane
        pass
    nume = ' '.join(p.titlu.split()) or None
    return {'nume': nume[:NUME_MAX] if nume else None, 'feed': urljoin(url, p.adresa_feed) if p.adresa_feed else None}


def verifica(tip, valoare, descarca_=None):
    descarca_ = descarca_ or descarca             # cautat la apel: testele inlocuiesc `descarca`
    gol = {'rezultat': None, 'nume': None, 'articole': None, 'cel_mai_nou': None, 'feed': None, 'eroare': None}
    if tip == 'reddit':
        return {**gol, 'rezultat': 'reddit', 'nume': 'r/' + valoare}
    try:
        final, _tip_continut, corp = descarca_(valoare)
    except Refuz as e:
        return {**gol, 'rezultat': 'nu_raspunde', 'eroare': str(e)}
    f = citeste_feed(corp)
    if f is not None:
        nume = (f['nume'] or urlsplit(final).hostname or '')[:NUME_MAX] or None
        return {**gol, 'rezultat': 'feed', 'nume': nume, 'articole': f['articole'], 'cel_mai_nou': f['cel_mai_nou']}
    p = citeste_pagina(corp, final)
    return {**gol, 'rezultat': 'pagina', 'nume': p['nume'], 'feed': p['feed']}


@stiri_surse_bp.route('/api/stiri/surse/verifica', methods=['POST'])
@login_required
def post_verifica():
    data = get_json_or_400()
    try:
        _obiect_cu(data, 'corpul', ('tip', 'valoare'))
        tip = data.get('tip')
        if tip not in ('rss', 'site', 'reddit'):
            raise EroareCorp('tip: rss, site sau reddit')
        if tip == 'reddit':
            valoare = _text(data.get('valoare'), 'valoare', 1, 40)
            valoare = re.sub(r'^/?r/', '', valoare)
            if not RE_SUBREDDIT.fullmatch(valoare):
                raise EroareCorp('valoare: numele subreddit-ului, 2-21 de caractere din [A-Za-z0-9_]')
        else:
            valoare = _url(data.get('valoare'), 'valoare')
    except EroareCorp as e:
        return _eroare(str(e), 400)
    rez = verifica(tip, valoare)
    logger.info('Stiri: verifica %s -> %s', urlsplit(valoare).hostname if tip != 'reddit' else 'reddit', rez['rezultat'])
    return jsonify({**rez, 'tip': tip, 'valoare': valoare})
