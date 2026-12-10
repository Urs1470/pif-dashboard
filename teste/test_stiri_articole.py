"""Articolele paginii News (v52): `/api/stiri/articole*`, `/api/stiri/evidentieri/*`, rezumatul cerut lui Torq si `ref.tip = stiri-articol`.

Torqa lucreaza cu tokenul de dispozitiv; doar `POST /api/stiri/articole` e al masinii (rulantul din Knowledge). Ceasul testului sta la ACUM
(`self.acum`) si il muta testul. Decizia: docs/decizii/2026-12-10-reader-articole.md.
"""

import hashlib
import sqlite3
import unittest
from datetime import timedelta

from _aplicatia import DEVICE, FULL
from blueprints import asistent, asistent_fir, stiri_rezumat
from test_sabloane_stiri import ACUM, CuStiri

SABLON = 'reddit-plc'
ALT = 'stirile-zilei'


def z(moment):
    return moment.strftime('%Y-%m-%dT%H:%M:%SZ')


def id_articol(sablon, url):
    return 'a_' + hashlib.sha1((sablon + '\n' + url).encode('utf-8')).hexdigest()[:16]


class CuArticole(CuStiri):

    def setUp(self):
        super().setUp()
        c = sqlite3.connect(self.db)
        try:
            c.execute('DELETE FROM stiri_evidentieri')
            c.execute('DELETE FROM stiri_articole')
            c.commit()
        finally:
            c.close()
        self.ok(self.creeaza(token=FULL, id=SABLON), 201)

    def art(self, n=1, **camp):
        a = {'url': 'https://www.reddit.com/r/PLC/comments/abc%d/x/' % n, 'titlu': 'Titlu %d' % n, 'sursa': 'r/PLC', 'tip_sursa': 'reddit',
             'grup': 'r/PLC', 'extras': 'Extras %d' % n, 'continut': 'Continut %d' % n, 'autor': 'pump_tech',
             'publicat': '2026-12-10T%02d:12:00Z' % (n % 24), 'scor': 40 + n, 'comentarii': 30 + n}
        a.update(camp)
        return a

    def trimite(self, articole, sablon=SABLON, token=FULL, **extra):
        return self.client.post('/api/stiri/articole', json={'sablon': sablon, 'articole': articole, **extra}, headers=self.h(token))

    def pune(self, *articole, sablon=SABLON):
        r = self.trimite(list(articole), sablon=sablon)
        self.ok(r)
        return [id_articol(sablon, a['url']) for a in articole]

    def lista(self, token=DEVICE, **params):
        r = self.client.get('/api/stiri/articole', query_string=params, headers=self.h(token))
        return self.ok(r)

    def ids_lista(self, **params):
        return [a['id'] for a in self.lista(**params)['articole']]

    def detaliu(self, id_, token=DEVICE):
        return self.ok(self.client.get('/api/stiri/articole/' + id_, headers=self.h(token)))

    def sql(self, interogare, *argumente):
        c = sqlite3.connect(self.db)
        try:
            c.row_factory = sqlite3.Row
            rez = c.execute(interogare, argumente).fetchall()
            c.commit()
            return rez
        finally:
            c.close()

    def evidentiaza(self, id_, text='un pasaj', **camp):
        r = self.client.post('/api/stiri/articole/%s/evidentieri' % id_, json={'text': text, **camp}, headers=self.h())
        return self.ok(r, 201)

    def fir(self):
        with asistent_fir.citire() as conn:
            return asistent_fir.toate(conn)


# --------------------------------------------------------------------------- autentificare

class Auth(CuArticole):

    A = 'a_0123456789abcdef'
    RUTE = (('post', '/api/stiri/articole'), ('get', '/api/stiri/articole'), ('get', '/api/stiri/articole/' + A),
            ('patch', '/api/stiri/articole/' + A), ('put', '/api/stiri/articole/' + A), ('post', '/api/stiri/articole/citite'),
            ('post', '/api/stiri/articole/%s/evidentieri' % A), ('patch', '/api/stiri/evidentieri/e_0123456789ab'),
            ('delete', '/api/stiri/evidentieri/e_0123456789ab'), ('post', '/api/stiri/articole/%s/rezuma' % A))

    def test_fara_token_401_pe_toate_rutele(self):
        for metoda, cale in self.RUTE:
            with self.subTest(metoda=metoda, cale=cale):
                self.assertEqual(getattr(self.client, metoda)(cale, json={}).status_code, 401)

    def test_token_gresit_401(self):
        for metoda, cale in self.RUTE:
            with self.subTest(metoda=metoda, cale=cale):
                self.assertEqual(getattr(self.client, metoda)(cale, json={}, headers={'Authorization': 'Bearer gresit'}).status_code, 401)

    def test_dispozitivul_nu_e_pe_lista_de_refuzuri(self):
        from utils import device_token_denied
        for metoda, cale in self.RUTE:
            self.assertFalse(device_token_denied(metoda.upper(), cale), (metoda, cale))

    def test_post_articole_cu_dispozitiv_403_si_nu_scrie_nimic(self):
        r = self.trimite([self.art()], token=DEVICE)
        self.assertEqual(r.status_code, 403)
        self.assertIn('error', r.get_json())
        self.assertEqual(self.sql('SELECT COUNT(*) FROM stiri_articole')[0][0], 0)
        self.ok(self.trimite([self.art()], token=FULL))

    def test_dispozitivul_poate_toate_celelalte(self):
        id_ = self.pune(self.art())[0]
        self.ok(self.client.get('/api/stiri/articole', headers=self.h(DEVICE)))
        self.ok(self.client.get('/api/stiri/articole/' + id_, headers=self.h(DEVICE)))
        self.ok(self.client.patch('/api/stiri/articole/' + id_, json={'citit': True}, headers=self.h(DEVICE)))
        self.ok(self.client.post('/api/stiri/articole/citite', json={'pana_la': '2026-12-11T00:00:00Z'}, headers=self.h(DEVICE)))
        e = self.ok(self.client.post('/api/stiri/articole/%s/evidentieri' % id_, json={'text': 'x'}, headers=self.h(DEVICE)), 201)
        self.ok(self.client.patch('/api/stiri/evidentieri/' + e['id'], json={'nota': 'n'}, headers=self.h(DEVICE)))
        self.ok(self.client.delete('/api/stiri/evidentieri/' + e['id'], headers=self.h(DEVICE)), 204)
        self.assertEqual(self.client.post('/api/stiri/articole/%s/rezuma' % id_, headers=self.h(DEVICE)).status_code, 202)
        self.assertTrue(asistent.asteapta_push(5))


# --------------------------------------------------------------------------- preluarea de la masina

class Preluare(CuArticole):

    def test_articole_noi_sunt_adaugate_cu_toate_campurile(self):
        a1, a2 = self.art(1), self.art(2, tip_sursa='rss', grup='Moldova', sursa='Control.com', scor=None, comentarii=None, autor=None)
        r = self.ok(self.trimite([a1, a2]))
        self.assertEqual(r, {'adaugate': 2, 'actualizate': 0, 'ignorate': 0})
        rand = self.sql('SELECT * FROM stiri_articole WHERE id = ?', id_articol(SABLON, a1['url']))[0]
        self.assertEqual(dict(rand), {
            'id': id_articol(SABLON, a1['url']), 'sablon': SABLON, 'grup': 'r/PLC', 'sursa': 'r/PLC', 'tip_sursa': 'reddit', 'url': a1['url'],
            'titlu': 'Titlu 1', 'extras': 'Extras 1', 'continut': 'Continut 1', 'autor': 'pump_tech', 'publicat': '2026-12-10T01:12:00Z',
            'adus': z(ACUM), 'scor': 41, 'comentarii': 31, 'citit': None, 'salvat': None, 'rezumat': None, 'rezumat_la': None,
            'rezumat_mesaj': None})
        rand2 = self.sql('SELECT scor, comentarii, autor, grup, tip_sursa FROM stiri_articole WHERE url = ?', a2['url'])[0]
        self.assertEqual(tuple(rand2), (None, None, None, 'Moldova', 'rss'))

    def test_id_e_a_si_16_cifre_hex_din_sha1_sablon_url(self):
        a = self.art()
        self.pune(a)
        self.assertEqual(self.ids_lista(), [id_articol(SABLON, a['url'])])
        self.assertRegex(self.ids_lista()[0], r'a_[0-9a-f]{16}')

    def test_acelasi_url_in_alt_sablon_e_alt_articol(self):
        self.ok(self.creeaza(token=FULL, id='alt', nume='Alt'), 201)
        a = self.art()
        self.pune(a)
        self.pune(a, sablon='alt')
        self.assertEqual(self.sql('SELECT COUNT(*) FROM stiri_articole')[0][0], 2)
        self.assertEqual(len(set(self.ids_lista(vedere='toate'))), 2)

    def test_repetarea_cererii_doar_actualizeaza_si_nu_atinge_starea(self):
        a = self.art()
        id_ = self.pune(a)[0]
        e = self.evidentiaza(id_)
        self.ok(self.client.patch('/api/stiri/articole/' + id_, json={'citit': True, 'salvat': True}, headers=self.h()))
        self.sql("UPDATE stiri_articole SET rezumat = 'Un rezumat', rezumat_la = ?, rezumat_mesaj = 'm_abcdef' WHERE id = ?", z(ACUM), id_)
        inainte = dict(self.sql('SELECT * FROM stiri_articole')[0])
        self.acum = ACUM + timedelta(hours=2)
        r = self.ok(self.trimite([a]))
        self.assertEqual(r, {'adaugate': 0, 'actualizate': 1, 'ignorate': 0})
        self.assertEqual(dict(self.sql('SELECT * FROM stiri_articole')[0]), inainte, 'nici `adus`, nici citit/salvat/rezumat nu se schimba')
        self.assertEqual(self.sql('SELECT COUNT(*) FROM stiri_articole')[0][0], 1)
        self.assertEqual([x['id'] for x in self.detaliu(id_)['evidentieri']], [e['id']])

    def test_actualizarea_schimba_titlu_extras_scor_comentarii_sursa_grup_autor_si_continut_doar_cand_e_mai_lung(self):
        a = self.art(continut='scurt')
        id_ = self.pune(a)[0]
        self.ok(self.trimite([dict(a, titlu='Titlu nou', extras='Extras nou', scor=99, comentarii=77, continut='mult mai lung acum',
                                   sursa='alta', grup='alt grup', autor='altcineva', publicat='2026-12-11T00:00:00Z')]))
        r = dict(self.sql('SELECT * FROM stiri_articole WHERE id = ?', id_)[0])
        self.assertEqual((r['titlu'], r['extras'], r['scor'], r['comentarii'], r['continut']), ('Titlu nou', 'Extras nou', 99, 77, 'mult mai lung acum'))
        self.assertEqual((r['sursa'], r['grup'], r['autor']), ('alta', 'alt grup', 'altcineva'), 'sursa, grupul si autorul vin din ultima colectare')
        self.assertEqual(r['publicat'], a['publicat'], 'publicat nu se schimba')
        self.ok(self.trimite([dict(a, continut='scurt')]))
        self.assertEqual(self.detaliu(id_)['continut'], 'mult mai lung acum', 'un continut mai scurt nu-l inlocuieste')
        self.ok(self.trimite([dict(a, continut='mult mai lung acum')]))
        self.assertEqual(self.detaliu(id_)['continut'], 'mult mai lung acum')

    def test_acelasi_url_de_doua_ori_in_aceeasi_cerere_e_un_singur_articol(self):
        a = self.art()
        self.assertEqual(self.ok(self.trimite([a, dict(a, titlu='Al doilea')])), {'adaugate': 1, 'actualizate': 1, 'ignorate': 0})
        self.assertEqual(self.sql('SELECT COUNT(*) FROM stiri_articole')[0][0], 1)

    def test_articolele_nevalide_se_sar_si_se_numara_restul_intra(self):
        rele = [
            'nu-e-obiect', None, 7,
            self.art(1, url='ftp://exemplu.ro/x'), self.art(2, url='javascript:alert(1)'), self.art(3, url='https://'), self.art(4, url='https://a.ro/x y'),
            self.art(5, url='https://a.ro/' + 'x' * 600), self.art(6, url=None), self.art(7, titlu=''), self.art(8, titlu='   '), self.art(9, titlu=5),
            self.art(10, sursa=''), self.art(11, tip_sursa='altceva'), self.art(12, tip_sursa=None), self.art(13, publicat='ieri'),
            self.art(14, publicat=5), self.art(15, scor=True), self.art(16, scor='42'), self.art(17, comentarii=1.5), self.art(18, scor=10 ** 12),
            self.art(19, grup=5), self.art(20, extras=['x']), self.art(21, continut=5), self.art(22, autor=5),
        ]
        bun = self.art(30)
        r = self.ok(self.trimite(rele + [bun]))
        self.assertEqual(r, {'adaugate': 1, 'actualizate': 0, 'ignorate': len(rele)})
        self.assertEqual(self.ids_lista(), [id_articol(SABLON, bun['url'])])

    def test_textele_prea_lungi_se_taie_nu_pierd_articolul(self):
        a = self.art(titlu='T' * 400, extras='E' * 500, continut='C' * 25000, autor='A' * 200, sursa='S' * 200, grup='G' * 200)
        id_ = self.pune(a)[0]
        r = dict(self.sql('SELECT * FROM stiri_articole WHERE id = ?', id_)[0])
        self.assertEqual((len(r['titlu']), len(r['extras']), len(r['continut']), len(r['autor']), len(r['sursa']), len(r['grup'])),
                         (300, 400, 20000, 80, 80, 80))

    def test_continutul_pastreaza_paragrafele_dar_nu_caracterele_de_control(self):
        id_ = self.pune(self.art(continut='  Primul.\r\n\r\nAl doilea\x00\x07 rand.\tcu tab  ', titlu='Doua\nlinii\x00 aici', url='https://a.ro/c'))[0]
        d = self.detaliu(id_)
        self.assertEqual(d['continut'], 'Primul.\n\nAl doilea   rand.\tcu tab')
        self.assertEqual(d['titlu'], 'Doua linii aici')

    def test_publicat_se_aduce_in_utc_cu_z_iar_lipsa_ramane_null(self):
        a = self.art(1, publicat='2026-12-10T10:12:00+02:00')
        b = self.art(2, publicat=None)
        c = self.art(3)
        del c['publicat']
        self.assertEqual(self.ok(self.trimite([a, b, c]))['adaugate'], 3)
        r = {x['url']: x['publicat'] for x in self.sql('SELECT url, publicat FROM stiri_articole')}
        self.assertEqual((r[a['url']], r[b['url']], r[c['url']]), ('2026-12-10T08:12:00Z', None, None))

    def test_corp_gresit_400_si_nimic_scris(self):
        cazuri = (
            ({'articole': []}, 'sablon'), ({'sablon': 5, 'articole': []}, 'sablon'), ({'sablon': 'Are Spatii', 'articole': []}, 'sablon'),
            ({'sablon': SABLON}, 'articole'), ({'sablon': SABLON, 'articole': 'x'}, 'articole'), ({'sablon': SABLON, 'articole': {}}, 'articole'),
            ({'sablon': SABLON, 'articole': [self.art()] * 301}, 'articole'), ({'sablon': SABLON, 'articole': [], 'altceva': 1}, 'altceva'),
        )
        for corp, cuvant in cazuri:
            with self.subTest(corp=str(corp)[:60]):
                r = self.client.post('/api/stiri/articole', json=corp, headers=self.h(FULL))
                self.assertEqual(r.status_code, 400)
                self.assertIn(cuvant, r.get_json()['error'])
        for brut in (b'', b'nu e json', b'[1, 2]', b'"text"'):
            with self.subTest(brut=brut):
                r = self.client.post('/api/stiri/articole', data=brut, content_type='application/json', headers=self.h(FULL))
                self.assertEqual(r.status_code, 400)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM stiri_articole')[0][0], 0)

    def test_exact_300_de_articole_intra(self):
        a = [self.art(url='https://a.ro/%d' % i) for i in range(300)]
        self.assertEqual(self.ok(self.trimite(a)), {'adaugate': 300, 'actualizate': 0, 'ignorate': 0})

    def test_sablon_necunoscut_404_si_nimic_scris(self):
        r = self.trimite([self.art()], sablon='nu-exista')
        self.assertEqual(r.status_code, 404)
        self.assertIn('error', r.get_json())
        self.assertEqual(self.sql('SELECT COUNT(*) FROM stiri_articole')[0][0], 0)

    def test_o_cerere_a_lui_ion_catre_torq_are_si_ea_articole(self):
        # `sabloane_stiri.tip = cerere` nu e exclus de contract: id-ul e al unui rand existent.
        self.ok(self.creeaza(token=FULL, id='cerere-1', nume='Cerere', tip='cerere'), 201)
        self.assertEqual(self.ok(self.trimite([self.art()], sablon='cerere-1'))['adaugate'], 1)


class Retentie(CuArticole):

    def vechi(self, zile, **camp):
        """Un articol cu `adus` de acum `zile` zile si o secunda, pus direct in baza: o preluare noua ar rula retentia si l-ar sterge pe cel dinainte."""
        n = len(self.sql('SELECT id FROM stiri_articole')) + 1
        a = self.art(n, **camp)
        id_ = id_articol(SABLON, a['url'])
        self.sql('INSERT INTO stiri_articole (id, sablon, sursa, tip_sursa, url, titlu, adus) VALUES (?, ?, ?, ?, ?, ?, ?)',
                 id_, SABLON, a['sursa'], a['tip_sursa'], a['url'], a['titlu'], z(ACUM - timedelta(days=zile, seconds=1)))
        return id_

    def ramase(self):
        return {r['id'] for r in self.sql('SELECT id FROM stiri_articole')}

    def test_articolele_de_peste_30_de_zile_nesalvate_si_fara_evidentieri_pleaca_la_urmatoarea_preluare(self):
        vechi = self.vechi(31)
        tanar = self.vechi(29)
        self.ok(self.trimite([self.art(9)]))
        self.assertNotIn(vechi, self.ramase())
        self.assertIn(tanar, self.ramase())

    def test_salvatul_si_evidentiatul_raman(self):
        salvat, evidentiat, simplu = self.vechi(60), self.vechi(60), self.vechi(60)
        self.ok(self.client.patch('/api/stiri/articole/' + salvat, json={'salvat': True}, headers=self.h()))
        self.evidentiaza(evidentiat)
        self.ok(self.trimite([]))                                # retentia ruleaza la fiecare POST, si fara articole
        self.assertEqual(self.ramase(), {salvat, evidentiat})
        self.assertEqual(self.sql('SELECT COUNT(*) FROM stiri_evidentieri')[0][0], 1)
        self.ok(self.client.patch('/api/stiri/articole/' + salvat, json={'salvat': False}, headers=self.h()))
        self.ok(self.trimite([]))
        self.assertEqual(self.ramase(), {evidentiat}, 'scos de la Read later, devine ca oricare altul')
        self.assertNotIn(simplu, self.ramase())

    def test_citit_nu_tine_articolul_peste_30_de_zile(self):
        id_ = self.vechi(40)
        self.ok(self.client.patch('/api/stiri/articole/' + id_, json={'citit': True}, headers=self.h()))
        self.ok(self.trimite([]))
        self.assertEqual(self.ramase(), set())

    def test_o_preluare_esuata_pe_sablon_necunoscut_nu_ruleaza_retentia(self):
        vechi = self.vechi(40)
        self.assertEqual(self.trimite([], sablon='nu-exista').status_code, 404)
        self.assertEqual(self.ramase(), {vechi})


# --------------------------------------------------------------------------- lista

class Lista(CuArticole):

    def test_forma_raspunsului(self):
        a = self.art(1)
        id_ = self.pune(a)[0]
        self.assertEqual(self.lista(), {
            'articole': [{'id': id_, 'sablon': SABLON, 'grup': 'r/PLC', 'sursa': 'r/PLC', 'tip_sursa': 'reddit', 'url': a['url'], 'titlu': 'Titlu 1',
                          'extras': 'Extras 1', 'autor': 'pump_tech', 'publicat': '2026-12-10T01:12:00Z', 'adus': z(ACUM), 'scor': 41,
                          'comentarii': 31, 'citit': None, 'salvat': None, 'are_rezumat': False, 'evidentieri': 0}],
            'urmator': None,
            'numar': {'necitite': 1, 'salvate': 0, 'evidentiate': 0, 'pe_sablon': {SABLON: 1, ALT: 0}}})

    def test_lista_goala(self):
        self.assertEqual(self.lista(), {'articole': [], 'urmator': None,
                                        'numar': {'necitite': 0, 'salvate': 0, 'evidentiate': 0, 'pe_sablon': {SABLON: 0, ALT: 0}}})

    def test_ordinea_e_publicat_sau_adus_descrescator_apoi_id_descrescator(self):
        vechi, nou, mijloc = self.art(1, publicat='2026-12-09T08:00:00Z'), self.art(2, publicat='2026-12-10T08:00:00Z'), self.art(3, publicat=None)
        i_vechi, i_nou, i_mijloc = self.pune(vechi, nou, mijloc)        # `mijloc` nu are publicat: conteaza `adus` = ACUM = 2026-12-10T08:00:00Z
        egale = sorted([i_nou, i_mijloc], reverse=True)
        self.assertEqual(self.ids_lista(), egale + [i_vechi])

    def test_necitite_e_implicit_iar_celelalte_vederi_filtreaza(self):
        a, b, c = self.pune(self.art(1), self.art(2), self.art(3))
        self.ok(self.client.patch('/api/stiri/articole/' + a, json={'citit': True}, headers=self.h()))
        self.ok(self.client.patch('/api/stiri/articole/' + b, json={'salvat': True}, headers=self.h()))
        self.evidentiaza(c)
        self.evidentiaza(c, text='alt pasaj')
        self.assertEqual(set(self.ids_lista()), {b, c})
        self.assertEqual(set(self.ids_lista(vedere='necitite')), {b, c})
        self.assertEqual(set(self.ids_lista(vedere='toate')), {a, b, c})
        self.assertEqual(self.ids_lista(vedere='salvate'), [b])
        self.assertEqual(self.ids_lista(vedere='evidentiate'), [c])
        rand_c = next(x for x in self.lista(vedere='toate')['articole'] if x['id'] == c)
        self.assertEqual(rand_c['evidentieri'], 2, 'numarul evidentierilor, nu al articolelor')

    def test_filtru_pe_sablon_dar_numerele_raman_pe_tot_depozitul(self):
        self.ok(self.creeaza(token=FULL, id='alt', nume='Alt'), 201)
        a = self.pune(self.art(1), self.art(2))
        b = self.pune(self.art(3), sablon='alt')[0]
        self.ok(self.client.patch('/api/stiri/articole/' + a[0], json={'salvat': True}, headers=self.h()))
        self.evidentiaza(b)
        self.assertEqual(self.ids_lista(sablon='alt'), [b])
        self.assertEqual(set(self.ids_lista()), set(a) | {b})
        for params in ({}, {'sablon': 'alt'}, {'sablon': SABLON, 'vedere': 'salvate', 'limita': '1'}):
            self.assertEqual(self.lista(**params)['numar'], {'necitite': 3, 'salvate': 1, 'evidentiate': 1,
                                                             'pe_sablon': {'alt': 1, SABLON: 2, ALT: 0}}, params)

    def test_numar_necitite_scade_la_citit_si_pe_sablon(self):
        a = self.pune(self.art(1), self.art(2))
        self.ok(self.client.patch('/api/stiri/articole/' + a[0], json={'citit': True}, headers=self.h()))
        n = self.lista()['numar']
        self.assertEqual((n['necitite'], n['pe_sablon'][SABLON]), (1, 1))
        self.assertEqual(n['necitite'], sum(n['pe_sablon'].values()))

    def test_articolele_unui_sablon_sters_ramase_apar_in_numar_cat_au_necitite(self):
        self.ok(self.creeaza(token=FULL, id='pleaca', nume='Pleaca'), 201)
        i = self.pune(self.art(1), sablon='pleaca')[0]
        self.ok(self.client.patch('/api/stiri/articole/' + i, json={'salvat': True}, headers=self.h()))
        self.ok(self.client.delete('/api/stiri/sabloane/pleaca', headers=self.h()), 204)
        n = self.lista()['numar']
        self.assertEqual(n['pe_sablon'].get('pleaca'), 1)
        self.assertEqual(n['necitite'], 1)

    def test_paginarea_cu_cursor_fara_goluri_si_fara_duplicate(self):
        articole = [self.art(url='https://a.ro/%02d' % i, publicat='2026-12-10T%02d:00:00Z' % (i // 2)) for i in range(11)]   # perechi cu acelasi moment
        toate = self.pune(*articole)
        asteptat = [x['id'] for x in sorted(self.sql('SELECT id, COALESCE(publicat, adus) AS k FROM stiri_articole'),
                                            key=lambda r: (r['k'], r['id']), reverse=True)]
        vazute, cursor, pagini = [], None, 0
        while True:
            params = {'limita': '4', 'vedere': 'toate'}
            if cursor:
                params['inainte'] = cursor
            r = self.lista(**params)
            pagini += 1
            vazute += [a['id'] for a in r['articole']]
            self.assertLessEqual(len(r['articole']), 4)
            cursor = r['urmator']
            if cursor is None:
                break
            self.assertEqual(len(r['articole']), 4, 'o pagina cu urmator e plina')
        self.assertEqual((pagini, vazute), (3, asteptat))
        self.assertEqual(sorted(vazute), sorted(toate))

    def test_pagina_exact_plina_ultima_nu_are_urmator(self):
        self.pune(*[self.art(url='https://a.ro/%d' % i) for i in range(4)])
        r = self.lista(limita='4')
        self.assertEqual((len(r['articole']), r['urmator']), (4, None))
        r = self.lista(limita='3')
        self.assertEqual(len(r['articole']), 3)
        self.assertIsNotNone(r['urmator'])
        self.assertEqual(len(self.lista(limita='3', inainte=r['urmator'])['articole']), 1)

    def test_citirea_intre_pagini_nu_muta_cursorul(self):
        ids = self.pune(*[self.art(url='https://a.ro/%d' % i, publicat='2026-12-10T0%d:00:00Z' % i) for i in range(5)])
        p1 = self.lista(limita='2')
        for a in p1['articole']:
            self.ok(self.client.patch('/api/stiri/articole/' + a['id'], json={'citit': True}, headers=self.h()))
        p2 = self.lista(limita='2', inainte=p1['urmator'])
        self.assertEqual([a['id'] for a in p1['articole']] + [a['id'] for a in p2['articole']], list(reversed(ids))[:4])

    def test_limita_si_parametri_gresiti_400(self):
        for params in ({'limita': '0'}, {'limita': '101'}, {'limita': '-1'}, {'limita': 'abc'}, {'limita': ''}, {'limita': '1.5'},
                       {'vedere': 'nimic'}, {'vedere': ''}, {'sablon': 'Are Spatii'}, {'sablon': ''}, {'inainte': 'nu-e-cursor'},
                       {'inainte': ''}, {'inainte': 'e30'}, {'inainte': '!!!'}):
            with self.subTest(params=params):
                r = self.client.get('/api/stiri/articole', query_string=params, headers=self.h())
                self.assertEqual(r.status_code, 400)
                self.assertIn('error', r.get_json())

    def test_cursor_facut_de_mana_cu_forma_gresita_400(self):
        import base64
        for continut in ('["x","a_0123456789abcdef"]', '["2026-12-10T08:00:00Z","x"]', '["2026-12-10T08:00:00Z"]', '{"a":1}', '[1,2]'):
            cursor = base64.urlsafe_b64encode(continut.encode()).decode().rstrip('=')
            with self.subTest(continut=continut):
                self.assertEqual(self.client.get('/api/stiri/articole', query_string={'inainte': cursor}, headers=self.h()).status_code, 400)

    def test_limita_100_si_1_sunt_valide(self):
        self.pune(self.art(1), self.art(2))
        self.assertEqual(len(self.lista(limita='100')['articole']), 2)
        self.assertEqual(len(self.lista(limita='1')['articole']), 1)

    def test_planul_interogarii_foloseste_indexurile(self):
        self.pune(self.art(1), self.art(2))
        c = sqlite3.connect(self.db)
        try:
            plan = ' '.join(r[3] for r in c.execute(
                "EXPLAIN QUERY PLAN SELECT a.id FROM stiri_articole a WHERE (COALESCE(a.publicat, a.adus), a.id) < ('2026-12-11T00:00:00Z', 'a_z') "
                'ORDER BY COALESCE(a.publicat, a.adus) DESC, a.id DESC LIMIT 5'))
        finally:
            c.close()
        self.assertIn('idx_stiri_articole_data', plan)
        self.assertNotIn('TEMP B-TREE', plan, 'sortarea o face indexul')


# --------------------------------------------------------------------------- detaliu si PATCH

class Articol(CuArticole):

    def test_detaliu_are_continut_rezumat_si_evidentieri_cele_vechi_intai(self):
        id_ = self.pune(self.art(1, continut='Paragraf unu.\n\nParagraf doi.'))[0]
        e1 = self.evidentiaza(id_, text='primul')
        self.acum = ACUM + timedelta(minutes=5)
        e2 = self.evidentiaza(id_, text='al doilea', inainte='ce era ', dupa=' ce urma', nota='De retinut')
        d = self.detaliu(id_)
        self.assertEqual({k: d[k] for k in ('id', 'continut', 'rezumat', 'rezumat_la', 'rezumat_cerut', 'citit', 'salvat', 'are_rezumat')},
                         {'id': id_, 'continut': 'Paragraf unu.\n\nParagraf doi.', 'rezumat': None, 'rezumat_la': None, 'rezumat_cerut': False,
                          'citit': None, 'salvat': None, 'are_rezumat': False})
        self.assertEqual(d['evidentieri'], [e1, e2])
        self.assertEqual(e2, {'id': e2['id'], 'text': 'al doilea', 'inainte': 'ce era ', 'dupa': ' ce urma', 'nota': 'De retinut',
                              'creat': z(ACUM + timedelta(minutes=5)), 'modificat': z(ACUM + timedelta(minutes=5))})
        for camp in ('id', 'sablon', 'grup', 'sursa', 'tip_sursa', 'url', 'titlu', 'extras', 'autor', 'publicat', 'adus', 'scor', 'comentarii'):
            self.assertIn(camp, d)

    def test_id_necunoscut_sau_de_forma_gresita_404(self):
        for id_ in ('a_0123456789abcdef', 'x', 'a_xyz', 'citite', 'A_0123456789ABCDEF'):
            with self.subTest(id_=id_):
                r = self.client.get('/api/stiri/articole/' + id_, headers=self.h())
                self.assertEqual(r.status_code, 404)
                self.assertIn('error', r.get_json())

    def test_patch_pune_si_scoate_momentele(self):
        id_ = self.pune(self.art())[0]
        r = self.ok(self.client.patch('/api/stiri/articole/' + id_, json={'citit': True}, headers=self.h()))
        self.assertEqual((r['citit'], r['salvat']), (z(ACUM), None))
        r = self.ok(self.client.patch('/api/stiri/articole/' + id_, json={'salvat': True, 'citit': False}, headers=self.h()))
        self.assertEqual((r['citit'], r['salvat']), (None, z(ACUM)))
        r = self.ok(self.client.patch('/api/stiri/articole/' + id_, json={'salvat': False}, headers=self.h()))
        self.assertEqual((r['citit'], r['salvat']), (None, None))
        self.assertEqual(set(r), set(self.lista(vedere='toate')['articole'][0]), 'raspunsul are forma randului din lista')

    def test_aceeasi_valoare_a_doua_oara_nu_schimba_nimic(self):
        id_ = self.pune(self.art())[0]
        self.ok(self.client.patch('/api/stiri/articole/' + id_, json={'citit': True, 'salvat': True}, headers=self.h()))
        self.acum = ACUM + timedelta(hours=3)
        r = self.ok(self.client.patch('/api/stiri/articole/' + id_, json={'citit': True, 'salvat': True}, headers=self.h()))
        self.assertEqual((r['citit'], r['salvat']), (z(ACUM), z(ACUM)), 'momentul ramane cel dintai')
        r = self.ok(self.client.patch('/api/stiri/articole/' + id_, json={'citit': False}, headers=self.h()))
        r = self.ok(self.client.patch('/api/stiri/articole/' + id_, json={'citit': False}, headers=self.h()))
        self.assertIsNone(r['citit'])

    def test_put_e_acelasi_lucru_cu_patch(self):
        id_ = self.pune(self.art())[0]
        r = self.ok(self.client.put('/api/stiri/articole/' + id_, json={'salvat': True}, headers=self.h()))
        self.assertEqual(r['salvat'], z(ACUM))

    def test_patch_gresit_400_si_nimic_schimbat(self):
        id_ = self.pune(self.art())[0]
        for corp in ({}, {'citit': 'da'}, {'citit': 1}, {'salvat': None}, {'citit': True, 'altceva': 1}, {'titlu': 'x'}, {'rezumat': 'x'}):
            with self.subTest(corp=corp):
                r = self.client.patch('/api/stiri/articole/' + id_, json=corp, headers=self.h())
                self.assertEqual(r.status_code, 400)
                self.assertIn('error', r.get_json())
        self.assertEqual(self.client.patch('/api/stiri/articole/' + id_, data=b'x', content_type='application/json', headers=self.h()).status_code, 400)
        self.assertEqual(dict(self.sql('SELECT citit, salvat FROM stiri_articole')[0]), {'citit': None, 'salvat': None})

    def test_patch_pe_articol_necunoscut_404(self):
        for id_ in ('a_0123456789abcdef', 'zzz'):
            self.assertEqual(self.client.patch('/api/stiri/articole/' + id_, json={'citit': True}, headers=self.h()).status_code, 404)


class Citite(CuArticole):

    def test_marcheaza_necititele_pana_la_moment_inclusiv_si_numara(self):
        a, b, c = self.pune(self.art(1, publicat='2026-12-10T01:00:00Z'), self.art(2, publicat='2026-12-10T02:00:00Z'),
                            self.art(3, publicat='2026-12-10T03:00:00Z'))
        r = self.ok(self.client.post('/api/stiri/articole/citite', json={'pana_la': '2026-12-10T02:00:00Z'}, headers=self.h()))
        self.assertEqual(r, {'marcate': 2})
        self.assertEqual(self.ids_lista(), [c])
        self.assertEqual(dict(self.sql('SELECT citit FROM stiri_articole WHERE id = ?', a)[0]), {'citit': z(ACUM)})
        self.assertEqual(self.ok(self.client.post('/api/stiri/articole/citite', json={'pana_la': '2026-12-10T02:00:00Z'}, headers=self.h())), {'marcate': 0},
                         'repetarea nu mai gaseste nimic')
        self.assertEqual(self.lista()['numar']['necitite'], 1)
        self.assertIsNotNone(b)

    def test_fara_publicat_conteaza_adus(self):
        self.pune(self.art(1, publicat=None))
        r = self.ok(self.client.post('/api/stiri/articole/citite', json={'pana_la': z(ACUM - timedelta(seconds=1))}, headers=self.h()))
        self.assertEqual(r, {'marcate': 0})
        r = self.ok(self.client.post('/api/stiri/articole/citite', json={'pana_la': z(ACUM)}, headers=self.h()))
        self.assertEqual(r, {'marcate': 1})

    def test_doar_sablonul_dat_si_nu_atinge_momentul_celor_deja_citite(self):
        self.ok(self.creeaza(token=FULL, id='alt', nume='Alt'), 201)
        a = self.pune(self.art(1))[0]
        b = self.pune(self.art(2), sablon='alt')[0]
        self.ok(self.client.patch('/api/stiri/articole/' + a, json={'citit': True}, headers=self.h()))
        self.acum = ACUM + timedelta(days=1)
        r = self.ok(self.client.post('/api/stiri/articole/citite', json={'sablon': 'alt', 'pana_la': '2026-12-31T00:00:00Z'}, headers=self.h()))
        self.assertEqual(r, {'marcate': 1})
        self.assertEqual(self.sql('SELECT citit FROM stiri_articole WHERE id = ?', a)[0][0], z(ACUM), 'cel deja citit isi pastreaza momentul')
        self.assertEqual(self.sql('SELECT citit FROM stiri_articole WHERE id = ?', b)[0][0], z(self.acum))

    def test_fara_sablon_le_marcheaza_pe_toate(self):
        self.ok(self.creeaza(token=FULL, id='alt', nume='Alt'), 201)
        self.pune(self.art(1))
        self.pune(self.art(2), sablon='alt')
        r = self.ok(self.client.post('/api/stiri/articole/citite', json={'pana_la': '2026-12-31T00:00:00Z'}, headers=self.h()))
        self.assertEqual(r, {'marcate': 2})

    def test_pana_la_cu_fus_se_aduce_la_utc(self):
        self.pune(self.art(1, publicat='2026-12-10T08:00:00Z'))
        self.assertEqual(self.ok(self.client.post('/api/stiri/articole/citite', json={'pana_la': '2026-12-10T09:59:59+02:00'}, headers=self.h())),
                         {'marcate': 0})
        self.assertEqual(self.ok(self.client.post('/api/stiri/articole/citite', json={'pana_la': '2026-12-10T10:00:00+02:00'}, headers=self.h())),
                         {'marcate': 1})

    def test_corp_gresit_400(self):
        self.pune(self.art())
        for corp in ({}, {'pana_la': 'ieri'}, {'pana_la': 5}, {'pana_la': None}, {'sablon': 'x', 'pana_la': 'nu'}, {'sablon': 5, 'pana_la': '2026-12-10T00:00:00Z'},
                     {'sablon': 'Are Spatii', 'pana_la': '2026-12-10T00:00:00Z'}, {'pana_la': '2026-12-10T00:00:00Z', 'altceva': 1}):
            with self.subTest(corp=corp):
                r = self.client.post('/api/stiri/articole/citite', json=corp, headers=self.h())
                self.assertEqual(r.status_code, 400)
        self.assertEqual(self.lista()['numar']['necitite'], 1)


# --------------------------------------------------------------------------- evidentieri

class Evidentieri(CuArticole):

    def setUp(self):
        super().setUp()
        self.id = self.pune(self.art())[0]

    def test_creare_201_cu_forma_din_contract(self):
        r = self.client.post('/api/stiri/articole/%s/evidentieri' % self.id, json={'text': 'ladder logic', 'inainte': 'in ', 'dupa': ' e', 'nota': 'verifica'},
                             headers=self.h())
        e = self.ok(r, 201)
        self.assertRegex(e['id'], r'e_[0-9a-f]{12}')
        self.assertEqual(e, {'id': e['id'], 'text': 'ladder logic', 'inainte': 'in ', 'dupa': ' e', 'nota': 'verifica', 'creat': z(ACUM), 'modificat': z(ACUM)})

    def test_doar_textul_e_obligatoriu_restul_are_valori_implicite(self):
        e = self.evidentiaza(self.id, text='x')
        self.assertEqual((e['inainte'], e['dupa'], e['nota']), ('', '', None))

    def test_textul_ramane_exact_cu_spatii_si_diacritice(self):
        e = self.evidentiaza(self.id, text='  Știrea \t mică\ncu rând nou  ')
        self.assertEqual(e['text'], '  Știrea \t mică\ncu rând nou  ')

    def test_contextul_prea_lung_se_taie_spre_pasaj(self):
        e = self.evidentiaza(self.id, inainte='a' * 30 + 'b' * 40, dupa='c' * 40 + 'd' * 30)
        self.assertEqual((e['inainte'], e['dupa']), ('b' * 40, 'c' * 40))

    def test_aceeasi_selectie_de_doua_ori_e_aceeasi_evidentiere(self):
        a = self.evidentiaza(self.id, text='pasaj', inainte='x', dupa='y')
        r = self.client.post('/api/stiri/articole/%s/evidentieri' % self.id, json={'text': 'pasaj', 'inainte': 'x', 'dupa': 'y'}, headers=self.h())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json(), a)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM stiri_evidentieri')[0][0], 1)
        self.acum = ACUM + timedelta(hours=1)
        r = self.client.post('/api/stiri/articole/%s/evidentieri' % self.id, json={'text': 'pasaj', 'inainte': 'x', 'dupa': 'y', 'nota': 'acum cu nota'},
                             headers=self.h())
        self.assertEqual((r.status_code, r.get_json()['id'], r.get_json()['nota'], r.get_json()['modificat']), (200, a['id'], 'acum cu nota', z(self.acum)))
        r = self.client.post('/api/stiri/articole/%s/evidentieri' % self.id, json={'text': 'pasaj', 'inainte': 'x', 'dupa': 'y', 'nota': 'alta'}, headers=self.h())
        self.assertEqual(r.get_json()['nota'], 'acum cu nota', 'o nota existenta nu se rescrie printr-o repetare')
        self.assertEqual(self.sql('SELECT COUNT(*) FROM stiri_evidentieri')[0][0], 1)

    def test_alt_context_inseamna_alta_evidentiere(self):
        self.evidentiaza(self.id, text='pasaj', inainte='x')
        self.evidentiaza(self.id, text='pasaj', inainte='z')
        self.assertEqual(self.sql('SELECT COUNT(*) FROM stiri_evidentieri')[0][0], 2)

    def test_creare_gresita_400(self):
        cazuri = ({}, {'text': ''}, {'text': '   '}, {'text': 5}, {'text': None}, {'text': 'x' * 2001}, {'text': 'x', 'nota': 'n' * 2001}, {'text': 'x', 'nota': 5},
                  {'text': 'x', 'inainte': 5}, {'text': 'x', 'dupa': ['a']}, {'text': 'x', 'altceva': 1}, {'text': 'x', 'articol': self.id})
        for corp in cazuri:
            with self.subTest(corp=str(corp)[:50]):
                r = self.client.post('/api/stiri/articole/%s/evidentieri' % self.id, json=corp, headers=self.h())
                self.assertEqual(r.status_code, 400)
                self.assertIn('error', r.get_json())
        self.assertEqual(self.sql('SELECT COUNT(*) FROM stiri_evidentieri')[0][0], 0)
        self.evidentiaza(self.id, text='x' * 2000)

    def test_articol_necunoscut_404(self):
        for id_ in ('a_0123456789abcdef', 'zzz'):
            r = self.client.post('/api/stiri/articole/%s/evidentieri' % id_, json={'text': 'x'}, headers=self.h())
            self.assertEqual(r.status_code, 404)

    def test_nota_se_schimba_se_goleste_si_ramane_la_fel_cand_nu_se_schimba(self):
        e = self.evidentiaza(self.id, nota='prima')
        self.acum = ACUM + timedelta(hours=1)
        r = self.ok(self.client.patch('/api/stiri/evidentieri/' + e['id'], json={'nota': 'a doua'}, headers=self.h()))
        self.assertEqual((r['nota'], r['creat'], r['modificat']), ('a doua', z(ACUM), z(self.acum)))
        self.acum = ACUM + timedelta(hours=2)
        r = self.ok(self.client.patch('/api/stiri/evidentieri/' + e['id'], json={'nota': 'a doua'}, headers=self.h()))
        self.assertEqual(r['modificat'], z(ACUM + timedelta(hours=1)), 'aceeasi nota: `modificat` nu se misca')
        r = self.ok(self.client.patch('/api/stiri/evidentieri/' + e['id'], json={'nota': None}, headers=self.h()))
        self.assertEqual(r['nota'], None)
        r = self.ok(self.client.patch('/api/stiri/evidentieri/' + e['id'], json={'nota': '  '}, headers=self.h()))
        self.assertEqual(r['nota'], None, 'o nota goala e fara nota')
        r = self.ok(self.client.put('/api/stiri/evidentieri/' + e['id'], json={'nota': 'prin PUT'}, headers=self.h()))
        self.assertEqual(r['nota'], 'prin PUT')
        self.assertEqual(set(r), {'id', 'text', 'inainte', 'dupa', 'nota', 'creat', 'modificat'})

    def test_patch_gresit_400_si_necunoscut_404(self):
        e = self.evidentiaza(self.id, nota='n')
        for corp in ({}, {'nota': 5}, {'nota': 'x' * 2001}, {'text': 'altul'}, {'nota': 'x', 'text': 'y'}):
            with self.subTest(corp=str(corp)[:40]):
                self.assertEqual(self.client.patch('/api/stiri/evidentieri/' + e['id'], json=corp, headers=self.h()).status_code, 400)
        self.assertEqual(self.sql('SELECT nota FROM stiri_evidentieri')[0][0], 'n')
        for id_ in ('e_0123456789ab', 'zzz'):
            self.assertEqual(self.client.patch('/api/stiri/evidentieri/' + id_, json={'nota': 'x'}, headers=self.h()).status_code, 404)

    def test_stergere_204_apoi_404_si_numerele_scad(self):
        e = self.evidentiaza(self.id)
        self.assertEqual(self.lista(vedere='toate')['numar']['evidentiate'], 1)
        self.assertEqual(self.client.delete('/api/stiri/evidentieri/' + e['id'], headers=self.h()).status_code, 204)
        r = self.client.delete('/api/stiri/evidentieri/' + e['id'], headers=self.h())
        self.assertEqual(r.status_code, 404)
        self.assertIn('error', r.get_json())
        self.assertEqual(self.lista(vedere='toate')['numar']['evidentiate'], 0)
        self.assertEqual(self.detaliu(self.id)['evidentieri'], [])
        self.assertEqual(self.client.delete('/api/stiri/evidentieri/zzz', headers=self.h()).status_code, 404)

    def test_numarul_de_articole_evidentiate_numara_articole_nu_evidentieri(self):
        self.evidentiaza(self.id, text='unu')
        self.evidentiaza(self.id, text='doi')
        self.assertEqual(self.lista()['numar']['evidentiate'], 1)

    def test_evidentierile_pleaca_odata_cu_articolul_cand_bazei_i_se_cer_cheile_straine(self):
        self.evidentiaza(self.id)
        c = sqlite3.connect(self.db)
        try:
            c.execute('PRAGMA foreign_keys = ON')
            c.execute('DELETE FROM stiri_articole WHERE id = ?', (self.id,))
            c.commit()
            self.assertEqual(c.execute('SELECT COUNT(*) FROM stiri_evidentieri').fetchone()[0], 0)
        finally:
            c.close()


# --------------------------------------------------------------------------- stergerea sablonului

class StergereSablon(CuArticole):

    def test_articolele_pleaca_cu_sablonul_in_afara_de_cele_salvate_sau_evidentiate(self):
        self.ok(self.creeaza(token=FULL, id='ramas', nume='Ramas'), 201)
        simplu, salvat, evidentiat, citit = self.pune(self.art(1), self.art(2), self.art(3), self.art(4))
        al_altuia = self.pune(self.art(5), sablon='ramas')[0]
        self.ok(self.client.patch('/api/stiri/articole/' + salvat, json={'salvat': True}, headers=self.h()))
        self.ok(self.client.patch('/api/stiri/articole/' + citit, json={'citit': True}, headers=self.h()))
        self.evidentiaza(evidentiat)
        self.assertEqual(self.client.delete('/api/stiri/sabloane/' + SABLON, headers=self.h()).status_code, 204)
        ramase = {r['id'] for r in self.sql('SELECT id FROM stiri_articole')}
        self.assertEqual(ramase, {salvat, evidentiat, al_altuia})
        self.assertNotIn(simplu, ramase)
        self.assertNotIn(citit, ramase, 'citit nu protejeaza')
        self.assertEqual(self.sql('SELECT COUNT(*) FROM stiri_evidentieri')[0][0], 1)
        self.assertEqual({a['id'] for a in self.lista(vedere='toate')['articole']}, {salvat, evidentiat, al_altuia})
        self.assertEqual(self.detaliu(salvat)['sablon'], SABLON, 'articolul ramas isi pastreaza sablonul')

    def test_stergerea_repetata_404_si_nu_mai_atinge_articole(self):
        i = self.pune(self.art(1))[0]
        self.client.delete('/api/stiri/sabloane/' + SABLON, headers=self.h())
        self.ok(self.creeaza(token=FULL, id=SABLON), 201)
        i2 = self.pune(self.art(2))[0]
        self.assertEqual(self.client.delete('/api/stiri/sabloane/inexistent', headers=self.h()).status_code, 404)
        self.assertEqual({r['id'] for r in self.sql('SELECT id FROM stiri_articole')}, {i2})
        self.assertNotEqual(i, i2)

    def test_sablonul_sistem_nu_se_sterge_si_articolele_lui_raman(self):
        i = self.pune(self.art(1), sablon=ALT)[0]
        self.assertEqual(self.client.delete('/api/stiri/sabloane/' + ALT, headers=self.h()).status_code, 409)
        self.assertEqual({r['id'] for r in self.sql('SELECT id FROM stiri_articole')}, {i})


# --------------------------------------------------------------------------- rezumat

class Rezumat(CuArticole):

    def setUp(self):
        super().setUp()
        self.id = self.pune(self.art(1, titlu='Un titlu despre un VFD'))[0]

    def tearDown(self):
        self.assertTrue(asistent.asteapta_push(5))
        super().tearDown()

    def cere(self, id_=None, token=DEVICE, **params):
        return self.client.post('/api/stiri/articole/%s/rezuma' % (id_ or self.id), query_string=params, headers=self.h(token))

    def raspunde(self, mesaj_id, text='Rezumat in doua propozitii. Alta propozitie.', **camp):
        corp = {'cine': 'asistent', 'tip': 'raspuns', 'text': text, 'raspuns_la': mesaj_id, **camp}
        r = self.client.post('/api/asistent/fir', json=corp, headers=self.h(FULL))
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['id']

    def mesaj(self, id_):
        return next(m for m in self.fir() if m['id'] == id_)

    def test_cererea_scrie_mesajul_lui_ion_in_fir_cu_loc_stiri_si_ref_articol(self):
        r = self.cere()
        self.assertEqual(r.status_code, 202, r.get_data(as_text=True))
        mesaj_id = r.get_json()['mesaj_id']
        self.assertEqual(set(r.get_json()), {'mesaj_id'})
        self.assertRegex(mesaj_id, r'm_[0-9a-f]{6}')
        m = self.mesaj(mesaj_id)
        self.assertEqual((m['cine'], m['tip'], m['loc'], m['stare'], m['text'], m['via']),
                         ('ion', 'mesaj', 'stiri', 'nou', 'Rezumă articolul: Un titlu despre un VFD', 'dispozitiv'))
        self.assertEqual(m['ref'], {'tip': 'stiri-articol', 'id': self.id, 'titlu': 'Un titlu despre un VFD', 'sursa': None, 'masina': None,
                                    'mod': 'discuta', 'citat': None})
        self.assertEqual(len(self.fir()), 1)
        d = self.detaliu(self.id)
        self.assertEqual((d['rezumat_cerut'], d['rezumat'], d['are_rezumat']), (True, None, False))
        self.assertEqual(self.sql('SELECT rezumat_mesaj FROM stiri_articole')[0][0], mesaj_id)

    def test_mesajul_e_cel_pe_care_il_preia_conducatorul(self):
        mesaj_id = self.cere().get_json()['mesaj_id']
        r = self.client.get('/api/asistent/fir/noi', headers=self.h(FULL))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertIn(mesaj_id, [m['id'] for m in r.get_json()])

    def test_titlul_lung_se_taie_in_ref_dar_nu_in_text(self):
        i = self.pune(self.art(2, titlu='L' * 300))[0]
        m = self.mesaj(self.cere(i).get_json()['mesaj_id'])
        self.assertEqual((len(m['ref']['titlu']), m['text']), (140, 'Rezumă articolul: ' + 'L' * 300))

    def test_mesajul_nu_apare_in_chat_ci_la_loc_stiri(self):
        mesaj_id = self.cere().get_json()['mesaj_id']
        chat = self.client.get('/api/asistent', query_string={'loc': 'chat'}, headers=self.h(DEVICE)).get_json()['fir']
        stiri_ = self.client.get('/api/asistent', query_string={'loc': 'stiri'}, headers=self.h(DEVICE)).get_json()['fir']
        self.assertNotIn(mesaj_id, [m['id'] for m in chat])
        self.assertEqual([m['id'] for m in stiri_], [mesaj_id])

    def test_cu_masina_si_cu_tokenul_de_masina_via_difera(self):
        m = self.mesaj(self.cere(token=FULL).get_json()['mesaj_id'])
        self.assertEqual((m['via'], m['loc']), ('masina', 'stiri'))

    def test_repetarea_cat_cererea_asteapta_da_acelasi_mesaj_fara_mesaj_nou(self):
        a = self.cere().get_json()['mesaj_id']
        self.acum = ACUM + timedelta(minutes=2, seconds=59)
        r = self.cere()
        self.assertEqual((r.status_code, r.get_json()), (202, {'mesaj_id': a}))
        self.assertEqual(len(self.fir()), 1)

    def test_dupa_trei_minute_fara_raspuns_cererea_se_reface(self):
        a = self.cere().get_json()['mesaj_id']
        self.acum = ACUM + timedelta(minutes=3)
        b = self.cere().get_json()['mesaj_id']
        self.assertNotEqual(a, b)
        self.assertEqual(len(self.fir()), 2)
        self.assertEqual(self.sql('SELECT rezumat_mesaj FROM stiri_articole')[0][0], b)

    def test_raspunsul_asistentului_intra_in_rezumat_fara_linia_sugestii_si_mesajul_ramane_in_afara_chatului(self):
        a = self.cere().get_json()['mesaj_id']
        self.acum = ACUM + timedelta(seconds=40)
        r_id = self.raspunde(a, 'Articolul descrie un fault F0001 la un ACS880.\nSe rezolva cu reset.\nSUGESTII: Mai multe | Altceva')
        d = self.detaliu(self.id)
        self.assertEqual((d['rezumat'], d['rezumat_la'], d['rezumat_cerut'], d['are_rezumat']),
                         ('Articolul descrie un fault F0001 la un ACS880.\nSe rezolva cu reset.', z(self.acum), False, True))
        self.assertEqual(self.mesaj(r_id)['loc'], 'stiri', 'raspunsul mosteneste locul parintelui, deci nu apare in chat')
        self.assertEqual([x['are_rezumat'] for x in self.lista(vedere='toate')['articole']], [True])

    def test_alte_tipuri_de_mesaj_ale_asistentului_nu_se_copiaza(self):
        a = self.cere().get_json()['mesaj_id']
        for tip in ('lucreaza', 'info', 'rezultat'):
            r = self.client.post('/api/asistent/fir', json={'cine': 'asistent', 'tip': tip, 'text': 'in lucru', 'raspuns_la': a}, headers=self.h(FULL))
            self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertIsNone(self.detaliu(self.id)['rezumat'])
        self.assertTrue(self.detaliu(self.id)['rezumat_cerut'])

    def test_raspuns_la_alt_mesaj_sau_fara_raspuns_la_nu_atinge_articolul(self):
        self.cere()
        self.raspunde('m_999999', 'Alt mesaj')
        r = self.client.post('/api/asistent/fir', json={'cine': 'asistent', 'tip': 'raspuns', 'text': 'Fara parinte'}, headers=self.h(FULL))
        self.assertEqual(r.status_code, 201)
        self.assertIsNone(self.detaliu(self.id)['rezumat'])

    def test_un_raspuns_care_e_doar_linia_sugestii_nu_se_copiaza_iar_primul_raspuns_bun_castiga(self):
        a = self.cere().get_json()['mesaj_id']
        self.raspunde(a, 'SUGESTII: x | y')
        self.assertIsNone(self.detaliu(self.id)['rezumat'])
        self.raspunde(a, 'Primul rezumat bun.')
        self.raspunde(a, 'Al doilea, care nu-l inlocuieste.')
        self.assertEqual(self.detaliu(self.id)['rezumat'], 'Primul rezumat bun.')

    def test_cu_rezumat_existent_409_iar_din_nou_il_goleste_pana_vine_cel_nou(self):
        a = self.cere().get_json()['mesaj_id']
        self.raspunde(a, 'Rezumatul vechi.')
        r = self.cere()
        self.assertEqual(r.status_code, 409)
        self.assertIn('error', r.get_json())
        self.assertEqual(len(self.fir()), 2, 'un 409 nu scrie niciun mesaj')
        self.assertEqual(self.detaliu(self.id)['rezumat'], 'Rezumatul vechi.')
        r = self.cere(din_nou='1')
        self.assertEqual(r.status_code, 202)
        b = r.get_json()['mesaj_id']
        self.assertNotEqual(a, b)
        d = self.detaliu(self.id)
        self.assertEqual((d['rezumat'], d['rezumat_la'], d['rezumat_cerut']), (None, None, True))
        self.assertEqual(self.cere(din_nou='1').get_json(), {'mesaj_id': b}, 'si cererea de refacere asteapta, nu se dubleaza')
        self.raspunde(a, 'Raspuns tardiv la cererea veche.')
        self.assertIsNone(self.detaliu(self.id)['rezumat'], 'doar raspunsul la ultima cerere conteaza')
        self.raspunde(b, 'Rezumatul nou.')
        self.assertEqual(self.detaliu(self.id)['rezumat'], 'Rezumatul nou.')

    def test_articol_necunoscut_404_si_nimic_scris(self):
        for id_ in ('a_0123456789abcdef', 'zzz'):
            r = self.cere(id_)
            self.assertEqual(r.status_code, 404)
            self.assertIn('error', r.get_json())
        self.assertEqual(self.fir(), [])

    def test_aceeasi_limita_pe_ora_ca_la_mesajele_lui_ion(self):
        for n in range(asistent.MESAJE_PE_ORA):
            r = self.client.post('/api/asistent/fir', json={'text': 'mesaj %d' % n}, headers=self.h(DEVICE))
            self.assertEqual(r.status_code, 201)
        r = self.cere()
        self.assertEqual(r.status_code, 429)
        self.assertIn('Retry-After', r.headers)
        self.assertEqual(self.sql('SELECT rezumat_mesaj FROM stiri_articole')[0][0], None)
        self.assertTrue(asistent.asteapta_push(5))

    def test_mesajul_de_cerere_si_rezumat_mesaj_sunt_o_singura_tranzactie(self):
        # Daca ceva pica DUPA ce mesajul a intrat in fir, mesajul se retrage odata cu tranzactia: nu ramane un mesaj fara articolul care il asteapta.
        orig = asistent.pune_mesaj_ion

        def pune_si_pica(*a, **k):
            orig(*a, **k)
            raise sqlite3.IntegrityError('simulat')
        asistent.pune_mesaj_ion = pune_si_pica
        try:
            self.assertEqual(self.cere().status_code, 500)
        finally:
            asistent.pune_mesaj_ion = orig
        self.assertIsNone(self.sql('SELECT rezumat_mesaj FROM stiri_articole')[0][0])
        self.assertEqual(self.fir(), [])


class CuratSugestii(unittest.TestCase):

    def test_curata_scoate_doar_linia_finala_cu_sugestii(self):
        self.assertEqual(stiri_rezumat.curata('Rezumat.\nSUGESTII: a | b'), 'Rezumat.')
        self.assertEqual(stiri_rezumat.curata('Rezumat.\n\nSUGESTII: a | b\n'), 'Rezumat.')
        self.assertEqual(stiri_rezumat.curata('Rezumat.\r\nsugestii: a'), 'Rezumat.')
        self.assertEqual(stiri_rezumat.curata('Rezumat fara linie.'), 'Rezumat fara linie.')
        self.assertEqual(stiri_rezumat.curata('Spune SUGESTII: in mijloc.\nSi inca o linie.'), 'Spune SUGESTII: in mijloc.\nSi inca o linie.')
        self.assertEqual(stiri_rezumat.curata('SUGESTII: a'), '')
        self.assertEqual(stiri_rezumat.curata(None), '')
        self.assertEqual(stiri_rezumat.curata('  spatii  '), 'spatii')


# --------------------------------------------------------------------------- ref.tip = stiri-articol si loc = stiri pe firul asistentului

class RefArticol(CuArticole):

    def tearDown(self):
        self.assertTrue(asistent.asteapta_push(5))
        super().tearDown()

    def ref(self, **camp):
        return {'tip': 'stiri-articol', 'id': 'a_0123456789abcdef', 'titlu': 'Un articol', **camp}

    def scrie(self, ref, token=DEVICE, **camp):
        return self.client.post('/api/asistent/fir', json={'text': 'Explica-mi', 'ref': ref, **camp}, headers=self.h(token))

    def test_mesajul_lui_ion_cu_ref_si_citat_se_pastreaza_si_ramane_in_chat(self):
        for token in (DEVICE, FULL):
            r = self.scrie(self.ref(citat='Fraza selectata de Ion.'), token)
            self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
            m = next(x for x in self.fir() if x['id'] == r.get_json()['id'])
            self.assertEqual(m['ref'], {'tip': 'stiri-articol', 'id': 'a_0123456789abcdef', 'titlu': 'Un articol', 'sursa': None, 'masina': None,
                                        'mod': 'discuta', 'citat': 'Fraza selectata de Ion.'})
            self.assertEqual(m['loc'], 'chat', 'un mesaj obisnuit al lui Ion e in chat; doar rezumatul are loc `stiri`')

    def test_fara_citat_cheia_exista_cu_null(self):
        r = self.scrie(self.ref())
        m = next(x for x in self.fir() if x['id'] == r.get_json()['id'])
        self.assertIn('citat', m['ref'])
        self.assertIsNone(m['ref']['citat'])
        self.assertIsNone(self.scrie(self.ref(citat=None)).get_json().get('error'))

    def test_citat_gresit_400(self):
        for citat in ('', 5, ['x'], 'x' * 1001, 'cu\x00control', '   '):
            with self.subTest(citat=str(citat)[:20]):
                r = self.scrie(self.ref(citat=citat))
                self.assertEqual(r.status_code, 400)
                self.assertIn('citat', r.get_json()['error'])
        self.assertEqual(self.scrie(self.ref(citat='x' * 1000)).status_code, 201)

    def test_citat_doar_la_stiri_articol(self):
        for tip in ('stiri', 'vault', 'task'):
            r = self.scrie({'tip': tip, 'id': 'x', 'titlu': 'T', 'citat': 'c'})
            self.assertEqual(r.status_code, 400, tip)
            self.assertIn('citat', r.get_json()['error'])

    def test_celelalte_campuri_ale_ref_raman_cele_vechi_si_titlul_e_obligatoriu(self):
        self.assertEqual(self.scrie({'tip': 'stiri-articol', 'id': 'a_0123456789abcdef'}).status_code, 400)
        self.assertEqual(self.scrie(self.ref(pagina=3)).status_code, 400)
        self.assertEqual(self.scrie(self.ref(titlu='T' * 141)).status_code, 400)

    def test_mesajul_asistentului_poate_purta_ref_si_loc_stiri_explicit(self):
        r = self.client.post('/api/asistent/fir', json={'cine': 'asistent', 'tip': 'info', 'text': 'Nota', 'loc': 'stiri', 'ref': self.ref(citat='c')},
                             headers=self.h(FULL))
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        m = next(x for x in self.fir() if x['id'] == r.get_json()['id'])
        self.assertEqual((m['loc'], m['ref']['tip']), ('stiri', 'stiri-articol'))

    def test_locul_stiri_e_valid_in_cerere_si_are_plafon_propriu(self):
        from blueprints import asistent_loc
        self.assertIn('stiri', asistent_loc.LOCURI)
        self.assertEqual(asistent_loc.PLAFOANE['stiri'], 300)
        r = self.client.get('/api/asistent', query_string={'loc': 'stiri'}, headers=self.h(DEVICE))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(asistent.CAPABILITATI.count('loc'), 1, 'capabilitatea `loc` ramane anuntata')

    def test_ref_tipuri_anunta_stiri_articol(self):
        for token in (DEVICE, FULL):
            v = self.client.get('/api/asistent', headers=self.h(token)).get_json()
            self.assertIn('stiri-articol', v['ref_tipuri'])
            self.assertIn('loc', v['capabilitati'])


if __name__ == '__main__':
    unittest.main()
