"""Stirile citite dintr-un rezultat (v53): `/api/stiri/rezultate/<id>/citite` si `.../citite/lot`.

Torqa arata „Editia de azi” stire cu stire: ce a citit Ion se pastreaza pe server, ca telefonul si PC-ul sa arate acelasi lucru. Cheia stirii o
face Torqa (`<sectiune>/<12 hex din sha1 al titlului>`); serverul o valideaza si o tine opaca. Randurile pleaca odata cu mesajul rezultatului din fir.
Decizia: docs/decizii/2026-12-11-stiri-citite.md.
"""

import sqlite3
import unittest
from unittest import mock

from _aplicatia import DEVICE, FULL
from blueprints import asistent_fir, asistent_loc
from test_sabloane_stiri import SISTEM, CuStiri

K1 = 'top-5/0123456789ab'
K2 = 'romania/ba9876543210'
K3 = 'ai/aaaaaaaaaaaa'


class CuCitite(CuStiri):

    def setUp(self):
        super().setUp()
        self.sql('DELETE FROM stiri_citite')

    def sql(self, interogare, *argumente):
        c = sqlite3.connect(self.db)
        try:
            c.row_factory = sqlite3.Row
            rez = c.execute(interogare, argumente).fetchall()
            c.commit()
            return rez
        finally:
            c.close()

    def rezultat(self, titlu='Știrile zilei, 11 dec', tip='rezultat'):
        r = self.client.post('/api/asistent/fir', json={'cine': 'asistent', 'tip': tip, 'titlu': titlu, 'text': '## Top 5\n\n1. **Titlu.** corp',
                                                         'ref': {'tip': 'stiri', 'id': SISTEM, 'titlu': titlu}}, headers=self.h(FULL))
        return self.ok(r, 201)['id']

    def url(self, id_, coada=''):
        return '/api/stiri/rezultate/%s/citite%s' % (id_, coada)

    def citite(self, id_, token=DEVICE):
        return self.ok(self.client.get(self.url(id_), headers=self.h(token)))

    def pune(self, id_, cheie, token=DEVICE, **extra):
        return self.client.put(self.url(id_), json={'cheie': cheie, **extra}, headers=self.h(token))

    def lot(self, id_, chei, token=DEVICE, **extra):
        return self.client.post(self.url(id_, '/lot'), json={'chei': chei, **extra}, headers=self.h(token))


class Auth(CuCitite):

    RUTE = (('get', '/api/stiri/rezultate/m_0123456789ab/citite'), ('put', '/api/stiri/rezultate/m_0123456789ab/citite'),
            ('patch', '/api/stiri/rezultate/m_0123456789ab/citite'), ('post', '/api/stiri/rezultate/m_0123456789ab/citite/lot'))

    def test_fara_token_401_pe_toate_rutele(self):
        for metoda, cale in self.RUTE:
            with self.subTest(metoda=metoda, cale=cale):
                self.assertEqual(getattr(self.client, metoda)(cale, json={}).status_code, 401)

    def test_token_gresit_401_si_nu_scrie_nimic(self):
        id_ = self.rezultat()
        for metoda, cale in self.RUTE:
            with self.subTest(metoda=metoda, cale=cale):
                r = getattr(self.client, metoda)(cale, json={'cheie': K1, 'chei': [K1]}, headers={'Authorization': 'Bearer gresit'})
                self.assertEqual(r.status_code, 401)
        r = self.client.put(self.url(id_), json={'cheie': K1}, headers={'Authorization': 'Bearer gresit'})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM stiri_citite')[0][0], 0)

    def test_dispozitivul_nu_e_pe_lista_de_refuzuri(self):
        from utils import device_token_denied
        for metoda, cale in self.RUTE:
            self.assertFalse(device_token_denied(metoda.upper(), cale), (metoda, cale))

    def test_dispozitivul_si_masina_pot_amandoua(self):
        id_ = self.rezultat()
        for token, cheie in ((DEVICE, K1), (FULL, K2)):
            self.ok(self.pune(id_, cheie, token=token))
        self.assertEqual(sorted(self.citite(id_, token=FULL)['citite']), sorted([K1, K2]))


class Citire(CuCitite):

    def test_un_rezultat_nou_nu_are_nicio_stire_citita(self):
        id_ = self.rezultat()
        self.assertEqual(self.citite(id_), {'rezultat': id_, 'citite': []})

    def test_cheile_vin_in_ordinea_citirii(self):
        id_ = self.rezultat()
        from datetime import timedelta
        for cheie in (K2, K1, K3):
            self.ok(self.pune(id_, cheie))
            self.acum += timedelta(seconds=5)
        self.assertEqual(self.citite(id_)['citite'], [K2, K1, K3])

    def test_fiecare_rezultat_isi_are_stirile_lui(self):
        a, b = self.rezultat('Știrile zilei, 10 dec'), self.rezultat('Știrile zilei, 11 dec')
        self.ok(self.pune(a, K1))
        self.assertEqual(self.citite(a)['citite'], [K1])
        self.assertEqual(self.citite(b)['citite'], [])

    def test_rezultat_necunoscut_404(self):
        for id_ in ('m_ffffffffffff', 'm_1', 'x', 'M_0123456789ab'):
            with self.subTest(id_=id_):
                r = self.client.get(self.url(id_), headers=self.h())
                self.assertEqual(r.status_code, 404)
                self.assertIn('error', r.get_json())

    def test_un_mesaj_care_nu_e_rezultat_dau_404(self):
        mesaj = self.rezultat(tip='raspuns', titlu='Un raspuns')
        self.assertEqual(self.client.get(self.url(mesaj), headers=self.h()).status_code, 404)
        self.assertEqual(self.pune(mesaj, K1).status_code, 404)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM stiri_citite')[0][0], 0)


class O_stire(CuCitite):

    def test_pune_citita(self):
        id_ = self.rezultat()
        r = self.ok(self.pune(id_, K1))
        self.assertEqual(r, {'rezultat': id_, 'cheie': K1, 'citita': True})
        self.assertEqual(self.citite(id_)['citite'], [K1])
        self.assertEqual([tuple(x) for x in self.sql('SELECT rezultat, cheie, la FROM stiri_citite')], [(id_, K1, '2026-12-10T08:00:00Z')])

    def test_scoate_citita(self):
        id_ = self.rezultat()
        self.pune(id_, K1)
        self.pune(id_, K2)
        r = self.ok(self.pune(id_, K1, citita=False))
        self.assertEqual(r, {'rezultat': id_, 'cheie': K1, 'citita': False})
        self.assertEqual(self.citite(id_)['citite'], [K2])

    def test_patch_e_acelasi_lucru(self):
        id_ = self.rezultat()
        self.ok(self.client.patch(self.url(id_), json={'cheie': K1}, headers=self.h()))
        self.assertEqual(self.citite(id_)['citite'], [K1])

    def test_repetat_nu_schimba_nimic_nici_momentul_citirii(self):
        from datetime import timedelta
        id_ = self.rezultat()
        self.ok(self.pune(id_, K1))
        prima = self.sql('SELECT la FROM stiri_citite')[0][0]
        self.acum += timedelta(minutes=30)
        self.ok(self.pune(id_, K1))
        self.assertEqual(self.sql('SELECT COUNT(*), MIN(la) FROM stiri_citite')[0][:], (1, prima))
        self.assertEqual(self.citite(id_)['citite'], [K1])

    def test_a_scoate_o_stire_necitita_e_tot_200(self):
        id_ = self.rezultat()
        self.ok(self.pune(id_, K1, citita=False))
        self.ok(self.pune(id_, K1, citita=False))
        self.assertEqual(self.citite(id_)['citite'], [])

    def test_citita_se_poate_pune_din_nou_dupa_ce_a_fost_scoasa(self):
        id_ = self.rezultat()
        self.pune(id_, K1)
        self.pune(id_, K1, citita=False)
        self.ok(self.pune(id_, K1))
        self.assertEqual(self.citite(id_)['citite'], [K1])

    def test_cheie_gresita_400_si_nu_scrie(self):
        id_ = self.rezultat()
        gresite = {'lipsa': None, 'goala': '', 'majuscule': 'Top-5/ABC', 'spatiu': 'top 5/abc', 'diacritice': 'românia/abc', 'underscore': 'top_5/abc',
                   'punct': 'top.5/abc', 'cale': '../etc', 'peste 80': 'a' * 81, 'numar': 5, 'lista': [K1], 'null': None, 'rand nou': 'a\nb',
                   'url': 'top-5%2fabc'}
        for eticheta, cheie in gresite.items():
            with self.subTest(eticheta):
                corp = {} if eticheta == 'lipsa' else {'cheie': cheie}
                r = self.client.put(self.url(id_), json=corp, headers=self.h())
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn('error', r.get_json())
        self.assertEqual(self.sql('SELECT COUNT(*) FROM stiri_citite')[0][0], 0)

    def test_cheia_de_80_de_caractere_e_buna(self):
        id_ = self.rezultat()
        cheie = 'a' * 80
        self.ok(self.pune(id_, cheie))
        self.assertEqual(self.citite(id_)['citite'], [cheie])
        self.assertEqual(self.pune(id_, 'a' * 81).status_code, 400)

    def test_corp_gresit_400(self):
        id_ = self.rezultat()
        for corp in ({'cheie': K1, 'altceva': 1}, {'cheie': K1, 'citita': 'da'}, {'cheie': K1, 'citita': 1}, {'cheie': K1, 'citita': None},
                     {'chei': [K1]}, [], 'x'):
            with self.subTest(corp=corp):
                r = self.client.put(self.url(id_), json=corp, headers=self.h())
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
        r = self.client.put(self.url(id_), data='nu e json', headers=self.h())
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM stiri_citite')[0][0], 0)

    def test_rezultat_necunoscut_404_chiar_cu_corp_bun(self):
        r = self.pune('m_ffffffffffff', K1)
        self.assertEqual(r.status_code, 404)
        self.assertIn('error', r.get_json())
        self.assertEqual(self.sql('SELECT COUNT(*) FROM stiri_citite')[0][0], 0)

    def test_corpul_gresit_bate_rezultatul_necunoscut(self):
        self.assertEqual(self.pune('m_ffffffffffff', 'GRESIT').status_code, 400)


class Un_lot(CuCitite):

    def test_marcheaza_mai_multe_deodata(self):
        id_ = self.rezultat()
        r = self.ok(self.lot(id_, [K1, K2, K3]))
        self.assertEqual(r, {'rezultat': id_, 'marcate': 3})
        self.assertEqual(sorted(self.citite(id_)['citite']), sorted([K1, K2, K3]))

    def test_repetat_da_marcate_0(self):
        id_ = self.rezultat()
        self.lot(id_, [K1, K2])
        self.assertEqual(self.ok(self.lot(id_, [K1, K2]))['marcate'], 0)
        self.assertEqual(self.ok(self.lot(id_, [K1, K3]))['marcate'], 1, 'doar K3 e nou')
        self.assertEqual(self.sql('SELECT COUNT(*) FROM stiri_citite')[0][0], 3)

    def test_cheile_care_se_repeta_in_lista_se_numara_o_data(self):
        id_ = self.rezultat()
        self.assertEqual(self.ok(self.lot(id_, [K1, K1, K2, K1]))['marcate'], 2)

    def test_scoate_un_lot(self):
        id_ = self.rezultat()
        self.lot(id_, [K1, K2, K3])
        self.assertEqual(self.ok(self.lot(id_, [K1, K3, 'nu/a-fost-citita'], citita=False))['marcate'], 2)
        self.assertEqual(self.citite(id_)['citite'], [K2])

    def test_plafonul_de_100_de_chei(self):
        id_ = self.rezultat()
        chei = ['sectiune/%012x' % n for n in range(100)]
        self.assertEqual(self.ok(self.lot(id_, chei))['marcate'], 100)
        r = self.lot(id_, chei + ['sectiune/%012x' % 100])
        self.assertEqual(r.status_code, 400)
        self.assertIn('error', r.get_json())
        self.assertEqual(self.sql('SELECT COUNT(*) FROM stiri_citite')[0][0], 100, 'lotul peste plafon nu scrie nimic')

    def test_lista_goala_sau_ne_lista_400(self):
        id_ = self.rezultat()
        for chei in ([], None, 'top-5/abc', {'a': 1}, 7):
            with self.subTest(chei=chei):
                self.assertEqual(self.lot(id_, chei).status_code, 400)
        self.assertEqual(self.client.post(self.url(id_, '/lot'), json={}, headers=self.h()).status_code, 400)

    def test_o_cheie_gresita_anuleaza_tot_lotul(self):
        id_ = self.rezultat()
        for chei in ([K1, 'GRESIT'], [K1, ''], [K1, 5], [K1, None], [K1, 'a' * 81]):
            with self.subTest(chei=chei):
                r = self.lot(id_, chei)
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
        self.assertEqual(self.sql('SELECT COUNT(*) FROM stiri_citite')[0][0], 0)

    def test_corp_gresit_400(self):
        id_ = self.rezultat()
        for corp in ({'chei': [K1], 'altceva': 1}, {'chei': [K1], 'citita': 'nu'}, {'cheie': K1}, [], 'x'):
            with self.subTest(corp=corp):
                r = self.client.post(self.url(id_, '/lot'), json=corp, headers=self.h())
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))

    def test_rezultat_necunoscut_404_si_nu_scrie(self):
        r = self.lot('m_ffffffffffff', [K1, K2])
        self.assertEqual(r.status_code, 404)
        self.assertIn('error', r.get_json())
        self.assertEqual(self.sql('SELECT COUNT(*) FROM stiri_citite')[0][0], 0)


class Stergerea_rezultatului(CuCitite):

    def test_randurile_pleaca_cu_mesajul_din_fir(self):
        a, b = self.rezultat('Știrile zilei, 10 dec'), self.rezultat('Știrile zilei, 11 dec')
        self.lot(a, [K1, K2])
        self.lot(b, [K1])
        with asistent_fir.scrie(0, stampileaza=False, taie=False) as t:
            t.conn.execute('DELETE FROM asistent_fir WHERE id = ?', (a,))
        self.assertEqual([tuple(x) for x in self.sql('SELECT rezultat, cheie FROM stiri_citite')], [(b, K1)])
        self.assertEqual(self.client.get(self.url(a), headers=self.h()).status_code, 404)
        self.assertEqual(self.citite(b)['citite'], [K1])

    def test_randurile_pleaca_cand_plafonul_firului_taie_mesajul(self):
        vechi = self.rezultat('Știrile zilei, 09 dec')
        self.lot(vechi, [K1, K2])
        loc = next(r['loc'] for r in self.ok(self.client.get('/api/stiri/rezultate', headers=self.h()))['rezultate'] if r['id'] == vechi)
        plafoane = {l: 2 for l in asistent_loc.LOCURI}
        with mock.patch.dict(asistent_loc.PLAFOANE, plafoane):
            self.rezultat('Știrile zilei, 10 dec')
            self.rezultat('Știrile zilei, 11 dec')
            self.rezultat('Știrile zilei, 12 dec')
        self.assertFalse(any(m['id'] == vechi for m in self.fir_complet()), 'plafonul a taiat cel mai vechi rezultat din locul %s' % loc)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM stiri_citite WHERE rezultat = ?', vechi)[0][0], 0)

    def fir_complet(self):
        with asistent_fir.citire() as conn:
            return asistent_fir.toate(conn)

    def test_stergerea_unui_rezultat_nu_atinge_stirile_altuia(self):
        a, b = self.rezultat('Știrile zilei, 10 dec'), self.rezultat('Știrile zilei, 11 dec')
        self.lot(b, [K1, K2, K3])
        with asistent_fir.scrie(0, stampileaza=False, taie=False) as t:
            t.conn.execute('DELETE FROM asistent_fir WHERE id = ?', (a,))
        self.assertEqual(self.sql('SELECT COUNT(*) FROM stiri_citite')[0][0], 3)


if __name__ == '__main__':
    unittest.main()
