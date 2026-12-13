"""Verificarea unei surse (`POST /api/stiri/surse/verifica`, blueprints/stiri_surse.py): feed, pagina cu feed, pagina fara, adresa care nu
raspunde, garda de retea privata. Nicio cerere nu iese din test: descarcarea si rezolvarea DNS sunt inlocuite."""

import io
import socket
import unittest
import urllib.error

from _aplicatia import CuAplicatia, DEVICE
from blueprints import stiri_surse

RSS = b'''<?xml version="1.0"?><rss version="2.0"><channel><title>Anthropic News</title>
<item><title>a</title><pubDate>Sun, 13 Dec 2026 09:12:00 +0000</pubDate></item>
<item><title>b</title><pubDate>Sat, 12 Dec 2026 07:00:00 +0000</pubDate></item></channel></rss>'''
ATOM = b'''<feed xmlns="http://www.w3.org/2005/Atom"><title>Simon</title><entry><updated>2026-12-10T10:00:00Z</updated></entry></feed>'''
PAGINA = b'''<html><head><title> IPN  agentie </title><link rel="alternate" type="application/rss+xml" href="/feed/"></head><body>x</body></html>'''


def rezolva_public(gazda, port):
    return [(socket.AF_INET, 0, 0, '', ('93.184.216.34', 0))]


class Functii(unittest.TestCase):

    def test_feed_rss(self):
        x = stiri_surse.verifica('rss', 'https://a.com/rss', lambda u: (u, 'application/rss+xml', RSS))
        self.assertEqual((x['rezultat'], x['nume'], x['articole'], x['cel_mai_nou']), ('feed', 'Anthropic News', 2, '2026-12-13T09:12:00Z'))

    def test_feed_atom(self):
        x = stiri_surse.verifica('rss', 'https://s.net/atom', lambda u: (u, 'application/atom+xml', ATOM))
        self.assertEqual((x['rezultat'], x['nume'], x['articole'], x['cel_mai_nou']), ('feed', 'Simon', 1, '2026-12-10T10:00:00Z'))

    def test_pagina_care_numeste_un_feed(self):
        x = stiri_surse.verifica('rss', 'https://ipn.md', lambda u: ('https://ipn.md/', 'text/html', PAGINA))
        self.assertEqual((x['rezultat'], x['nume'], x['feed']), ('pagina', 'IPN agentie', 'https://ipn.md/feed/'))

    def test_pagina_fara_feed(self):
        x = stiri_surse.verifica('site', 'https://a.md', lambda u: (u, 'text/html', b'<html><title>A</title></html>'))
        self.assertEqual((x['rezultat'], x['feed']), ('pagina', None))

    def test_xml_stricat_e_pagina(self):
        x = stiri_surse.verifica('rss', 'https://a.md', lambda u: (u, 'text/xml', b'<?xml version="1.0"?><rss><channel>'))
        self.assertEqual(x['rezultat'], 'pagina')

    def test_nu_raspunde(self):
        def pica(u):
            raise stiri_surse.Refuz('HTTP 503')
        x = stiri_surse.verifica('rss', 'https://a.md/rss', pica)
        self.assertEqual((x['rezultat'], x['eroare']), ('nu_raspunde', 'HTTP 503'))

    def test_reddit_nu_se_descarca(self):
        x = stiri_surse.verifica('reddit', 'PLC', lambda u: self.fail('nu se descarca'))
        self.assertEqual((x['rezultat'], x['nume']), ('reddit', 'r/PLC'))

    def test_garda_refuza_reteaua_privata(self):
        for ip in ('127.0.0.1', '10.0.0.5', '192.168.0.107', '169.254.169.254', '::1'):
            with self.subTest(ip=ip):
                with self.assertRaises(stiri_surse.Refuz):
                    stiri_surse.descarca('http://x.test/', rezolva=lambda g, p, ip=ip: [(0, 0, 0, '', (ip, 0))],
                                         deschide=lambda *a, **k: self.fail('nu se deschide'))

    def test_garda_verifica_si_redirectarea(self):
        pasi = []

        def rezolva(g, p):
            pasi.append(g)
            return [(0, 0, 0, '', ('10.0.0.1' if g == 'intern.test' else '93.184.216.34', 0))]

        def deschide(cerere, timeout):
            raise urllib.error.HTTPError(cerere.full_url, 302, 'Found', {'Location': 'http://intern.test/x'}, io.BytesIO())
        with self.assertRaises(stiri_surse.Refuz):
            stiri_surse.descarca('https://public.test/', rezolva=rezolva, deschide=deschide)
        self.assertEqual(pasi, ['public.test', 'intern.test'])

    def test_http_eroare_si_timp(self):
        def e404(cerere, timeout):
            raise urllib.error.HTTPError(cerere.full_url, 404, 'NF', {}, io.BytesIO())

        def timp(cerere, timeout):
            raise urllib.error.URLError(socket.timeout('timed out'))
        with self.assertRaisesRegex(stiri_surse.Refuz, 'HTTP 404'):
            stiri_surse.descarca('https://a.test/', rezolva=rezolva_public, deschide=e404)
        with self.assertRaisesRegex(stiri_surse.Refuz, 'nu raspunde'):
            stiri_surse.descarca('https://a.test/', rezolva=rezolva_public, deschide=timp)


class Ruta(CuAplicatia):

    def setUp(self):
        super().setUp()
        self.patch(self.app_module, 'RATE_LIMIT', 100000)
        self.cerute = []

        def descarca(u):
            self.cerute.append(u)
            return u, 'application/rss+xml', RSS
        self.patch(stiri_surse, 'descarca', descarca)

    def post(self, corp, token=DEVICE):
        return self.client.post('/api/stiri/surse/verifica', json=corp, headers=self.bearer(token) if token else {})

    def test_fara_token_401(self):
        self.assertEqual(self.post({'tip': 'rss', 'valoare': 'https://a.com/rss'}, token=None).status_code, 401)

    def test_dispozitivul_verifica(self):
        r = self.post({'tip': 'rss', 'valoare': ' https://a.com/rss '})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        x = r.get_json()
        self.assertEqual((x['rezultat'], x['articole'], x['valoare'], x['tip']), ('feed', 2, 'https://a.com/rss', 'rss'))
        self.assertEqual(self.cerute, ['https://a.com/rss'])

    def test_reddit_cu_r_slash(self):
        x = self.post({'tip': 'reddit', 'valoare': 'r/PLC'}).get_json()
        self.assertEqual((x['rezultat'], x['valoare']), ('reddit', 'PLC'))
        self.assertEqual(self.cerute, [])

    def test_corp_gresit_400(self):
        for corp in ({'tip': 'rss'}, {'tip': 'x', 'valoare': 'https://a.com'}, {'tip': 'rss', 'valoare': 'ftp://a.com'},
                     {'tip': 'reddit', 'valoare': 'a b'}, {'tip': 'rss', 'valoare': 'https://a.com', 'alt': 1}):
            with self.subTest(corp=corp):
                self.assertEqual(self.post(corp).status_code, 400)
        self.assertEqual(self.cerute, [])


if __name__ == '__main__':
    unittest.main()
