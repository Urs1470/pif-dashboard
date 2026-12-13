"""Sabloanele de stiri (v51): `/api/stiri/sabloane`, `/api/stiri/rezultate` si `ref.tip = stiri` pe firul asistentului.

Torqa lucreaza cu tokenul de dispozitiv (si cu id facut pe telefon, deci un POST repetat trebuie sa dea 409, nu o a doua copie);
doar `PUT .../rulare` e al masinii (rulantul din Knowledge). Decizia: docs/decizii/2026-12-10-sabloane-stiri.md.
"""

import json
import os
import sqlite3
import unittest
from datetime import datetime, timedelta, timezone

from _aplicatia import CuAplicatia, DEVICE, FULL
from blueprints import asistent, asistent_fir, stiri

ACUM = datetime(2026, 12, 10, 8, 0, 0, tzinfo=timezone.utc)
SISTEM = 'stirile-zilei'


class CuStiri(CuAplicatia):

    def setUp(self):
        super().setUp()
        self.dir = os.path.join(self.dir_temp(), 'asistent')
        self.patch(asistent, 'DIR_ASISTENT', self.dir)
        self.acum = ACUM
        self.patch(asistent, '_acum', lambda: self.acum)
        self.patch(stiri, '_acum', lambda: self.acum)
        self.patch(self.app_module, 'RATE_LIMIT', 100000)
        with asistent_fir.scrie(0, stampileaza=False, taie=False) as t:          # baza e a clasei, nu a testului
            t.conn.execute('DELETE FROM asistent_fir')
        c = sqlite3.connect(self.db)
        try:
            c.execute('DELETE FROM sabloane_stiri')
            c.commit()
        finally:
            c.close()
        import database
        c = sqlite3.connect(self.db)
        try:
            database.asigura_sabloane_stiri(c)
            # sablonul sistem e mai vechi decat orice se creeaza in test (ceasul testului sta la ACUM)
            c.execute("UPDATE sabloane_stiri SET creat = '2026-12-01T00:00:00Z', modificat = '2026-12-01T00:00:00Z'")
            c.commit()
        finally:
            c.close()

    def tearDown(self):
        self.assertTrue(asistent.asteapta_push(5), 'coada de push nu s-a golit')
        super().tearDown()

    def h(self, token=DEVICE):
        return self.bearer(token) if token else {}

    def lista(self, token=DEVICE):
        r = self.client.get('/api/stiri/sabloane', headers=self.h(token))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()['sabloane']

    def ids(self):
        return [s['id'] for s in self.lista()]

    def un(self, id_, token=DEVICE):
        return next(s for s in self.lista(token) if s['id'] == id_)

    def creeaza(self, token=DEVICE, **corp):
        corp.setdefault('id', 'reddit-plc')
        corp.setdefault('nume', 'Reddit PLC')
        return self.client.post('/api/stiri/sabloane', json=corp, headers=self.h(token))

    def ok(self, r, cod=200):
        self.assertEqual(r.status_code, cod, r.get_data(as_text=True))
        return r.get_json() if r.status_code != 204 else None

    def rand(self, id_):
        c = sqlite3.connect(self.db)
        try:
            return c.execute('SELECT * FROM sabloane_stiri WHERE id = ?', (id_,)).fetchone()
        finally:
            c.close()


class Auth(CuStiri):

    RUTE = (('get', '/api/stiri/sabloane'), ('post', '/api/stiri/sabloane'), ('put', '/api/stiri/sabloane/x'),
            ('delete', '/api/stiri/sabloane/x'), ('post', '/api/stiri/sabloane/x/ruleaza'), ('put', '/api/stiri/sabloane/x/rulare'),
            ('get', '/api/stiri/rezultate'))

    def test_fara_token_401_pe_toate_rutele(self):
        for metoda, cale in self.RUTE:
            with self.subTest(metoda=metoda, cale=cale):
                r = getattr(self.client, metoda)(cale, json={})
                self.assertEqual(r.status_code, 401)

    def test_token_gresit_401(self):
        for metoda, cale in self.RUTE:
            with self.subTest(metoda=metoda, cale=cale):
                r = getattr(self.client, metoda)(cale, json={}, headers={'Authorization': 'Bearer gresit'})
                self.assertEqual(r.status_code, 401)

    def test_dispozitivul_nu_e_pe_lista_de_refuzuri(self):
        from utils import device_token_denied
        for metoda, cale in (('GET', '/api/stiri/sabloane'), ('POST', '/api/stiri/sabloane'), ('PUT', '/api/stiri/sabloane/x'),
                             ('DELETE', '/api/stiri/sabloane/x'), ('POST', '/api/stiri/sabloane/x/ruleaza'),
                             ('GET', '/api/stiri/rezultate')):
            self.assertFalse(device_token_denied(metoda, cale), (metoda, cale))

    def test_rulare_e_doar_a_masinii(self):
        r = self.client.put('/api/stiri/sabloane/%s/rulare' % SISTEM, json={'stare': 'lucreaza'}, headers=self.h(DEVICE))
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.un(SISTEM)['rulare'], {}, 'un 403 nu scrie nimic')
        r = self.client.put('/api/stiri/sabloane/%s/rulare' % SISTEM, json={'stare': 'lucreaza'}, headers=self.h(FULL))
        self.assertEqual(r.status_code, 200)

    def test_rulare_cu_dispozitiv_403_chiar_si_pentru_un_id_necunoscut(self):
        r = self.client.put('/api/stiri/sabloane/nu-exista/rulare', json={'stare': 'gata'}, headers=self.h(DEVICE))
        self.assertEqual(r.status_code, 403)

    def test_masina_are_voie_pe_toate_celelalte(self):
        self.ok(self.creeaza(token=FULL), 201)
        self.assertIn('reddit-plc', self.ids())
        self.ok(self.client.put('/api/stiri/sabloane/reddit-plc', json={'nume': 'Alt nume'}, headers=self.h(FULL)))
        self.ok(self.client.post('/api/stiri/sabloane/reddit-plc/ruleaza', headers=self.h(FULL)))
        self.ok(self.client.delete('/api/stiri/sabloane/reddit-plc', headers=self.h(FULL)), 204)


class Sablonul_sistem_sadit(CuStiri):

    def test_baza_noua_are_stirile_zilei(self):
        s = self.lista()
        self.assertEqual([x['id'] for x in s], [SISTEM])
        x = s[0]
        self.assertEqual({k: v for k, v in x.items() if k not in ('creat', 'modificat')},
                         {'id': SISTEM, 'tip': 'sablon', 'nume': 'Știrile zilei', 'cerinta': '', 'surse': [], 'sectiuni': [],
                          'fereastra_ore': 24, 'program': {'tip': 'zilnic', 'ora': '06:00'}, 'sistem': True, 'ordine': 0,
                          'context': None, 'cerut_la': None, 'rulare': {}})
        self.assertRegex(x['creat'], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')

    def test_nu_se_sterge(self):
        r = self.client.delete('/api/stiri/sabloane/' + SISTEM, headers=self.h())
        self.assertEqual(r.status_code, 409, r.get_data(as_text=True))
        self.assertIn('error', r.get_json())
        self.assertEqual(self.ids(), [SISTEM])

    def test_tipul_nu_se_schimba(self):
        r = self.client.put('/api/stiri/sabloane/' + SISTEM, json={'tip': 'cerere'}, headers=self.h())
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.lista()[0]['tip'], 'sablon')
        # acelasi tip trimis iar (Torqa retrimite obiectul intreg) nu e o schimbare
        self.ok(self.client.put('/api/stiri/sabloane/' + SISTEM, json={'tip': 'sablon', 'cerinta': 'fara sport'}, headers=self.h()))

    def test_sursele_se_scriu_sectiunile_se_ignora_restul_se_schimba(self):
        r = self.client.put('/api/stiri/sabloane/' + SISTEM, headers=self.h(), json={
            'surse': [{'tip': 'rss', 'valoare': 'https://exemplu.ro/feed'}], 'sectiuni': [{'titlu': 'X', 'max': 3}],
            'cerinta': 'mai mult despre drive-uri', 'fereastra_ore': 168, 'program': {'tip': 'zilnic', 'ora': '07:15'}})
        x = self.ok(r)
        self.assertEqual((x['surse'], x['sectiuni']), ([{'tip': 'rss', 'valoare': 'https://exemplu.ro/feed'}], []))
        self.assertEqual((x['cerinta'], x['fereastra_ore'], x['program']),
                         ('mai mult despre drive-uri', 168, {'tip': 'zilnic', 'ora': '07:15'}))
        self.assertTrue(x['sistem'])

    def test_editia_tine_peste_40_de_surse(self):
        surse = [{'tip': 'rss', 'valoare': 'https://s%d.ro/feed' % i, 'grup': 'G%d' % (i % 7)} for i in range(62)]
        x = self.ok(self.client.put('/api/stiri/sabloane/' + SISTEM, headers=self.h(), json={'surse': surse}))
        self.assertEqual(len(x['surse']), 62)
        prea = [{'tip': 'rss', 'valoare': 'https://s%d.ro/feed' % i} for i in range(stiri.SURSE_SISTEM_MAX + 1)]
        self.assertEqual(self.client.put('/api/stiri/sabloane/' + SISTEM, headers=self.h(), json={'surse': prea}).status_code, 400)

    def test_o_a_doua_rulare_a_seedului_nu_schimba_randul(self):
        import database
        inainte = self.rand(SISTEM)
        c = sqlite3.connect(self.db)
        try:
            database.asigura_sabloane_stiri(c)
            database.asigura_sabloane_stiri(c)
            c.commit()
        finally:
            c.close()
        self.assertEqual(self.rand(SISTEM), inainte)

    def test_nu_se_poate_crea_unul_sistem(self):
        r = self.creeaza(id=SISTEM)
        self.assertEqual(r.status_code, 409)
        r = self.creeaza(id='alt-sistem', sistem=True)
        self.assertEqual(self.ok(r, 201)['sistem'], False, '`sistem` din corp se ignora')


class Creare(CuStiri):

    def test_minim_cu_valorile_implicite(self):
        x = self.ok(self.creeaza(), 201)
        self.assertEqual({k: v for k, v in x.items() if k not in ('creat', 'modificat')},
                         {'id': 'reddit-plc', 'tip': 'sablon', 'nume': 'Reddit PLC', 'cerinta': '', 'surse': [], 'sectiuni': [],
                          'fereastra_ore': 24, 'program': {'tip': 'manual'}, 'sistem': False, 'ordine': 0, 'context': None,
                          'cerut_la': None, 'rulare': {}})
        self.assertEqual(x['creat'], '2026-12-10T08:00:00Z')
        self.assertEqual(x['modificat'], x['creat'])

    def test_complet(self):
        corp = {'id': 'cerere-20261210080000-ab12', 'tip': 'cerere', 'nume': 'Ce s-a scris despre STO', 'cerinta': 'Ultimele 7 zile.\nFara reclame.',
                'surse': [{'tip': 'reddit', 'valoare': 'PLC'}, {'tip': 'rss', 'valoare': 'https://exemplu.ro/feed.xml'},
                          {'tip': 'site', 'valoare': 'http://exemplu.ro/stiri'}],
                'sectiuni': [{'titlu': 'Siguranță', 'max': 5}, {'titlu': 'Piață', 'max': 20}], 'fereastra_ore': 168,
                'program': {'tip': 'saptamanal', 'ora': '07:30', 'zi': 1}, 'ordine': 3,
                'context': {'sablon': SISTEM, 'zi': '2026-12-10'}}
        x = self.ok(self.creeaza(**corp), 201)
        for k, v in corp.items():
            self.assertEqual(x[k], v, k)
        self.assertEqual(self.un('cerere-20261210080000-ab12'), x)

    def test_fara_id_serverul_alege_unul(self):
        r = self.client.post('/api/stiri/sabloane', json={'nume': 'Fara id'}, headers=self.h())
        x = self.ok(r, 201)
        self.assertRegex(x['id'], r'^[a-z0-9_-]{1,40}$')

    def test_acelasi_id_a_doua_oara_da_409_si_nu_schimba_nimic(self):
        self.ok(self.creeaza(nume='Primul'), 201)
        r = self.creeaza(nume='Al doilea')
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.get_json(), {'error': 'Exista deja', 'id': 'reddit-plc'})
        self.assertEqual([s['nume'] for s in self.lista() if s['id'] == 'reddit-plc'], ['Primul'])

    def test_cursa_pierduta_la_insert_da_tot_409(self):
        # `id_ocupat` nu a vazut randul, dar INSERT-ul da peste el: aceeasi cerere sosita in paralel.
        from unittest import mock
        self.ok(self.creeaza(nume='Primul'), 201)
        with mock.patch.object(stiri, 'id_ocupat', return_value=None):
            r = self.creeaza(nume='Al doilea')
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.get_json(), {'error': 'Exista deja', 'id': 'reddit-plc'})

    def test_ordinea_listei_sabloane_intai_apoi_ordine_si_creat(self):
        self.ok(self.creeaza(id='c1', tip='cerere', nume='C1', ordine=0), 201)
        self.acum += timedelta(minutes=1)
        self.ok(self.creeaza(id='s2', nume='S2', ordine=2), 201)
        self.acum += timedelta(minutes=1)
        self.ok(self.creeaza(id='s1', nume='S1', ordine=1), 201)
        self.acum += timedelta(minutes=1)
        self.ok(self.creeaza(id='s3', nume='S3', ordine=1), 201)
        self.assertEqual(self.ids(), [SISTEM, 's1', 's3', 's2', 'c1'])

    def test_corp_gresit_da_400_si_nu_scrie(self):
        sursa = {'tip': 'rss', 'valoare': 'https://exemplu.ro/feed'}
        gresite = {
            'id mare': {'id': 'A'},                                  # litere mari nu sunt in RE_ID
            'id lung': {'id': 'a' * 41},
            'id nu e text': {'id': 7},
            'nume gol': {'nume': '   '},
            'nume lung': {'nume': 'x' * 81},
            'nume cu rand nou': {'nume': 'a\nb'},
            'nume nu e text': {'nume': 5},
            'nume lipsa': {'nume': None},
            'tip': {'tip': 'altceva'},
            'cerinta lunga': {'cerinta': 'x' * 4001},
            'cerinta numar': {'cerinta': 3},
            'surse nu e lista': {'surse': 'rss'},
            'prea multe surse': {'surse': [sursa] * 41},
            'sursa nu e obiect': {'surse': ['https://exemplu.ro']},
            'sursa tip': {'surse': [{'tip': 'twitter', 'valoare': 'x'}]},
            'sursa fara valoare': {'surse': [{'tip': 'rss'}]},
            'sursa camp in plus': {'surse': [dict(sursa, extra=1)]},
            'reddit cu r/': {'surse': [{'tip': 'reddit', 'valoare': 'r/PLC'}]},
            'reddit prea scurt': {'surse': [{'tip': 'reddit', 'valoare': 'a'}]},
            'reddit prea lung': {'surse': [{'tip': 'reddit', 'valoare': 'a' * 22}]},
            'reddit caractere': {'surse': [{'tip': 'reddit', 'valoare': 'plc-x'}]},
            'rss ftp': {'surse': [{'tip': 'rss', 'valoare': 'ftp://exemplu.ro/feed'}]},
            'rss fara gazda': {'surse': [{'tip': 'rss', 'valoare': 'https://'}]},
            'rss javascript': {'surse': [{'tip': 'site', 'valoare': 'javascript:alert(1)'}]},
            'rss cu spatiu': {'surse': [{'tip': 'rss', 'valoare': 'https://exemplu.ro/a b'}]},
            'rss lung': {'surse': [{'tip': 'rss', 'valoare': 'https://exemplu.ro/' + 'a' * 300}]},
            'rss nu e text': {'surse': [{'tip': 'rss', 'valoare': 5}]},
            'sectiuni nu e lista': {'sectiuni': {}},
            'prea multe sectiuni': {'sectiuni': [{'titlu': 'T', 'max': 1}] * 13},
            'sectiune fara max': {'sectiuni': [{'titlu': 'T'}]},
            'sectiune titlu gol': {'sectiuni': [{'titlu': '', 'max': 1}]},
            'sectiune titlu lung': {'sectiuni': [{'titlu': 'x' * 81, 'max': 1}]},
            'sectiune max 0': {'sectiuni': [{'titlu': 'T', 'max': 0}]},
            'sectiune max 21': {'sectiuni': [{'titlu': 'T', 'max': 21}]},
            'sectiune max bool': {'sectiuni': [{'titlu': 'T', 'max': True}]},
            'sectiune max text': {'sectiuni': [{'titlu': 'T', 'max': '3'}]},
            'sectiune camp in plus': {'sectiuni': [{'titlu': 'T', 'max': 1, 'x': 1}]},
            'fereastra 0': {'fereastra_ore': 0},
            'fereastra 721': {'fereastra_ore': 721},
            'fereastra bool': {'fereastra_ore': True},
            'fereastra text': {'fereastra_ore': '24'},
            'fereastra zecimal': {'fereastra_ore': 24.5},
            'program text': {'program': 'zilnic'},
            'program tip': {'program': {'tip': 'lunar'}},
            'program manual cu ora': {'program': {'tip': 'manual', 'ora': '06:00'}},
            'program zilnic fara ora': {'program': {'tip': 'zilnic'}},
            'program ora 24:00': {'program': {'tip': 'zilnic', 'ora': '24:00'}},
            'program ora 6:00': {'program': {'tip': 'zilnic', 'ora': '6:00'}},
            'program zilnic cu zi': {'program': {'tip': 'zilnic', 'ora': '06:00', 'zi': 1}},
            'program saptamanal fara zi': {'program': {'tip': 'saptamanal', 'ora': '06:00'}},
            'program zi 0': {'program': {'tip': 'saptamanal', 'ora': '06:00', 'zi': 0}},
            'program zi 8': {'program': {'tip': 'saptamanal', 'ora': '06:00', 'zi': 8}},
            'ordine text': {'ordine': '1'},
            'ordine bool': {'ordine': True},
            'context text': {'context': 'x'},
            'context camp in plus': {'context': {'sablon': None, 'zi': None, 'x': 1}},
            'context sablon numar': {'context': {'sablon': 3, 'zi': None}},
            'camp necunoscut': {'rutina': 'zilnic'},
            'surogat singur': {'nume': '\ud800'},
        }
        for eticheta, corp in gresite.items():
            with self.subTest(eticheta):
                # `json=` nu poate scrie un surogat singur; il trimitem ca text JSON cu escape
                r = self.client.post('/api/stiri/sabloane', data=json.dumps({'id': 'x1', 'nume': 'N', **corp}, ensure_ascii=True),
                                     content_type='application/json', headers=self.h())
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIsInstance(r.get_json().get('error'), str)
        self.assertEqual(self.ids(), [SISTEM], 'niciun 400 nu a scris')

    def test_corp_care_nu_e_json_obiect(self):
        for corp in (None, [], 'x'):
            r = self.client.post('/api/stiri/sabloane', json=corp, headers=self.h())
            self.assertEqual(r.status_code, 400, corp)
        r = self.client.post('/api/stiri/sabloane', data='nu e json', content_type='application/json', headers=self.h())
        self.assertEqual(r.status_code, 400)

    def test_se_acepta_obiectul_intreg_retrimis(self):
        # Torqa retrimite ce a primit: campurile doar de citire se ignora.
        x = self.ok(self.creeaza(), 201)
        r = self.client.post('/api/stiri/sabloane', json={**x, 'id': 'copie', 'sistem': True, 'rulare': {'stare': 'gata'}, 'cerut_la': 'x'},
                             headers=self.h())
        y = self.ok(r, 201)
        self.assertEqual((y['sistem'], y['rulare'], y['cerut_la']), (False, {}, None))

    def test_normalizeaza_spatiile(self):
        x = self.ok(self.creeaza(nume='  Cu spatii  ', cerinta='  text  ',
                                 surse=[{'tip': 'rss', 'valoare': ' https://exemplu.ro/f '}]), 201)
        self.assertEqual((x['nume'], x['cerinta'], x['surse'][0]['valoare']), ('Cu spatii', 'text', 'https://exemplu.ro/f'))


class Modificare(CuStiri):

    def setUp(self):
        super().setUp()
        self.ok(self.creeaza(cerinta='initial', ordine=4, surse=[{'tip': 'reddit', 'valoare': 'PLC'}],
                             sectiuni=[{'titlu': 'A', 'max': 2}]), 201)
        self.acum += timedelta(minutes=5)

    def put(self, corp, id_='reddit-plc', token=DEVICE):
        return self.client.put('/api/stiri/sabloane/' + id_, json=corp, headers=self.h(token))

    def get(self, id_='reddit-plc'):
        return next(s for s in self.lista() if s['id'] == id_)

    def test_merge_partial_pastreaza_restul(self):
        x = self.ok(self.put({'nume': 'Reddit automatizari', 'fereastra_ore': 168}))
        self.assertEqual((x['nume'], x['fereastra_ore']), ('Reddit automatizari', 168))
        self.assertEqual((x['cerinta'], x['ordine'], x['surse'], x['sectiuni']),
                         ('initial', 4, [{'tip': 'reddit', 'valoare': 'PLC'}], [{'titlu': 'A', 'max': 2}]))
        self.assertEqual(x['creat'], '2026-12-10T08:00:00Z')
        self.assertEqual(x['modificat'], '2026-12-10T08:05:00Z')

    def test_toate_campurile(self):
        x = self.ok(self.put({'nume': 'N', 'cerinta': 'C', 'surse': [{'tip': 'site', 'valoare': 'https://exemplu.ro'}],
                              'sectiuni': [], 'fereastra_ore': 720, 'program': {'tip': 'saptamanal', 'ora': '18:00', 'zi': 7},
                              'ordine': 9, 'tip': 'cerere'}))
        self.assertEqual((x['nume'], x['cerinta'], x['surse'], x['sectiuni'], x['fereastra_ore'], x['program'], x['ordine'], x['tip']),
                         ('N', 'C', [{'tip': 'site', 'valoare': 'https://exemplu.ro'}], [], 720,
                          {'tip': 'saptamanal', 'ora': '18:00', 'zi': 7}, 9, 'cerere'))

    def test_cerere_devine_sablon(self):
        self.ok(self.put({'tip': 'cerere'}))
        self.assertEqual(self.get()['tip'], 'cerere')
        self.ok(self.put({'tip': 'sablon'}))
        self.assertEqual(self.get()['tip'], 'sablon')

    def test_aceleasi_valori_nu_schimba_nici_modificat(self):
        x = self.ok(self.put({'nume': 'Reddit PLC', 'cerinta': 'initial', 'ordine': 4}))
        self.assertEqual(x['modificat'], '2026-12-10T08:00:00Z')

    def test_corp_gol_nu_schimba_nimic(self):
        self.assertEqual(self.ok(self.put({}))['modificat'], '2026-12-10T08:00:00Z')

    def test_obiectul_intreg_retrimis_se_accepta(self):
        x = self.get()
        y = self.ok(self.put({**x, 'nume': 'Schimbat', 'sistem': True, 'rulare': {'stare': 'gata'}, 'cerut_la': 'x', 'context': {'sablon': None, 'zi': None}}))
        self.assertEqual(y['nume'], 'Schimbat')
        self.assertEqual((y['sistem'], y['rulare'], y['cerut_la'], y['context']), (False, {}, None, None))

    def test_inexistent_404(self):
        r = self.put({'nume': 'x'}, id_='nu-exista')
        self.assertEqual(r.status_code, 404)
        self.assertIn('error', r.get_json())

    def test_400_nu_schimba_nimic_nici_campurile_valide_din_acelasi_corp(self):
        r = self.put({'nume': 'Nou', 'fereastra_ore': 0})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.get()['nume'], 'Reddit PLC')
        for corp in ({'nume': ''}, {'nume': 'x' * 81}, {'tip': 'x'}, {'surse': 'x'}, {'sectiuni': [{'titlu': 'T'}]}, {'program': {'tip': 'zilnic'}},
                     {'ordine': 'a'}, {'cerinta': 5}, {'rutina': 1}, {'surse': [{'tip': 'reddit', 'valoare': 'r/PLC'}]}):
            with self.subTest(corp):
                self.assertEqual(self.put(corp).status_code, 400)

    def test_id_si_sistem_nu_se_schimba_prin_put(self):
        self.ok(self.put({'id': 'altul', 'sistem': True, 'nume': 'N'}))
        self.assertEqual((self.get()['id'], self.get()['sistem']), ('reddit-plc', False))
        self.assertNotIn('altul', self.ids())

    def test_context_si_rulare_nu_se_schimba_prin_put(self):
        self.ok(self.put({'context': {'sablon': 'x', 'zi': None}, 'rulare': {'stare': 'gata'}}))
        self.assertEqual((self.get()['context'], self.get()['rulare']), (None, {}))

    def test_fara_corp_json_400(self):
        r = self.client.put('/api/stiri/sabloane/reddit-plc', data='x', content_type='application/json', headers=self.h())
        self.assertEqual(r.status_code, 400)


class Stergere(CuStiri):

    def test_sterge_apoi_404(self):
        self.ok(self.creeaza(), 201)
        r = self.client.delete('/api/stiri/sabloane/reddit-plc', headers=self.h())
        self.assertEqual(r.status_code, 204)
        self.assertEqual(r.get_data(), b'')
        self.assertEqual(self.ids(), [SISTEM])
        r = self.client.delete('/api/stiri/sabloane/reddit-plc', headers=self.h())
        self.assertEqual(r.status_code, 404)
        self.assertIn('error', r.get_json())

    def test_mesajele_vechi_ale_unui_sablon_sters_raman_in_fir(self):
        self.ok(self.creeaza(), 201)
        self.rezultat('reddit-plc', 'Reddit PLC, 10 dec')
        self.ok(self.client.delete('/api/stiri/sabloane/reddit-plc', headers=self.h()), 204)
        self.assertEqual(len(self.rezultate()), 1)

    def rezultat(self, sablon, titlu, **camp):
        r = self.client.post('/api/asistent/fir', headers=self.h(FULL), json={
            'cine': 'asistent', 'tip': 'rezultat', 'titlu': titlu, 'text': 'x', 'ref': {'tip': 'stiri', 'id': sablon, 'titlu': titlu}, **camp})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))

    def rezultate(self, **q):
        r = self.client.get('/api/stiri/rezultate', query_string=q, headers=self.h())
        return self.ok(r)['rezultate']


class Ruleaza(CuStiri):

    def setUp(self):
        super().setUp()
        self.ok(self.creeaza(), 201)
        self.acum += timedelta(hours=1)

    def ruleaza(self, id_='reddit-plc', token=DEVICE):
        return self.client.post('/api/stiri/sabloane/%s/ruleaza' % id_, headers=self.h(token))

    def rulare(self, corp, id_='reddit-plc', token=FULL):
        return self.client.put('/api/stiri/sabloane/%s/rulare' % id_, json=corp, headers=self.h(token))

    def test_pune_cerut_la_si_asteapta(self):
        x = self.ok(self.ruleaza())
        self.assertEqual(x['cerut_la'], '2026-12-10T09:00:00Z')
        self.assertEqual(x['rulare'], {'stare': 'asteapta', 'la': '2026-12-10T09:00:00Z'})
        self.assertEqual(self.rand('reddit-plc')[11], '2026-12-10T09:00:00Z')

    def test_inexistent_404(self):
        self.assertEqual(self.ruleaza('nu-exista').status_code, 404)

    def test_cat_lucreaza_de_sub_45_de_minute_da_409(self):
        self.ok(self.ruleaza())
        self.ok(self.rulare({'stare': 'lucreaza', 'masina': 'server'}))
        self.acum += timedelta(minutes=44, seconds=59)
        r = self.ruleaza()
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.get_json(), {'error': 'Ruleaza deja'})
        self.assertEqual(self.un('reddit-plc')['rulare']['stare'], 'lucreaza', '409 nu schimba nimic')
        self.assertEqual(self.un('reddit-plc')['cerut_la'], '2026-12-10T09:00:00Z')

    def test_o_rulare_lucreaza_de_peste_45_de_minute_e_abandonata(self):
        self.ok(self.rulare({'stare': 'lucreaza', 'masina': 'server'}))
        self.acum += timedelta(minutes=45)
        x = self.ok(self.ruleaza())
        self.assertEqual(x['rulare']['stare'], 'asteapta')
        self.assertEqual(x['cerut_la'], '2026-12-10T09:45:00Z')

    def test_dupa_gata_sau_esuat_se_poate_cere_iar(self):
        for stare in ('gata', 'esuat'):
            with self.subTest(stare):
                self.ok(self.rulare({'stare': stare}))
                self.assertEqual(self.ok(self.ruleaza())['rulare']['stare'], 'asteapta')

    def test_cererea_repetata_cat_asteapta_doar_muta_cerut_la(self):
        self.ok(self.ruleaza())
        self.acum += timedelta(minutes=2)
        x = self.ok(self.ruleaza())
        self.assertEqual((x['rulare']['stare'], x['cerut_la']), ('asteapta', '2026-12-10T09:02:00Z'))
        self.assertEqual(self.ids().count('reddit-plc'), 1)

    def test_rulare_scrie_corpul_plus_la(self):
        x = self.ok(self.rulare({'stare': 'lucreaza', 'masina': 'server'}))
        self.assertEqual(x['rulare'], {'stare': 'lucreaza', 'masina': 'server', 'la': '2026-12-10T09:00:00Z'})
        self.acum += timedelta(minutes=3)
        x = self.ok(self.rulare({'stare': 'gata', 'masina': 'server', 'mesaj_id': 'm_00012a'}))
        self.assertEqual(x['rulare'], {'stare': 'gata', 'masina': 'server', 'mesaj_id': 'm_00012a', 'la': '2026-12-10T09:03:00Z'})
        x = self.ok(self.rulare({'stare': 'esuat', 'eroare': 'timeout la Reddit', 'mesaj_id': None}))
        self.assertEqual(x['rulare'], {'stare': 'esuat', 'mesaj_id': None, 'eroare': 'timeout la Reddit', 'la': '2026-12-10T09:03:00Z'})
        self.assertEqual(self.un('reddit-plc')['rulare'], x['rulare'])

    def test_mesaj_id_intreg_se_accepta_si_el(self):
        self.assertEqual(self.ok(self.rulare({'stare': 'gata', 'mesaj_id': 42}))['rulare']['mesaj_id'], 42)

    def test_rulare_nu_atinge_cerut_la(self):
        self.ok(self.ruleaza())
        self.acum += timedelta(minutes=1)
        x = self.ok(self.rulare({'stare': 'lucreaza'}))
        self.assertEqual(x['cerut_la'], '2026-12-10T09:00:00Z')

    def test_rulare_inexistent_404(self):
        self.assertEqual(self.rulare({'stare': 'gata'}, id_='nu-exista').status_code, 404)

    def test_rulare_corp_gresit_400(self):
        for corp in ({}, {'stare': 'altceva'}, {'stare': 5}, {'stare': 'gata', 'x': 1}, {'stare': 'gata', 'masina': ''},
                     {'stare': 'gata', 'masina': 'x' * 41}, {'stare': 'gata', 'masina': 5}, {'stare': 'gata', 'mesaj_id': 'abc'},
                     {'stare': 'gata', 'mesaj_id': True}, {'stare': 'gata', 'mesaj_id': -1}, {'stare': 'gata', 'mesaj_id': 1.5},
                     {'stare': 'esuat', 'eroare': 'x' * 1001}, {'stare': 'esuat', 'eroare': 7}, {'stare': 'gata', 'la': 'x'}):
            with self.subTest(corp):
                self.assertEqual(self.rulare(corp).status_code, 400)
        self.assertEqual(self.un('reddit-plc')['rulare'], {}, 'niciun 400 nu a scris')

    def test_rulare_fara_json_400(self):
        r = self.client.put('/api/stiri/sabloane/reddit-plc/rulare', data='x', content_type='application/json', headers=self.h(FULL))
        self.assertEqual(r.status_code, 400)


class RefStiri(CuStiri):

    def ref(self, **camp):
        return {'tip': 'stiri', 'id': SISTEM, 'titlu': 'Știrile zilei · 10 dec', **camp}

    def test_get_anunta_stiri(self):
        for token in (DEVICE, FULL):
            v = self.client.get('/api/asistent', headers=self.h(token)).get_json()
            self.assertEqual(v['ref_tipuri'][-2:], ['stiri', 'stiri-articol'])

    def test_mesajul_lui_ion_cu_ref_stiri_de_pe_dispozitiv_si_de_pe_masina(self):
        for token in (DEVICE, FULL):
            with self.subTest(token=token):
                r = self.client.post('/api/asistent/fir', json={'text': 'Ce e nou la STO?', 'ref': self.ref(id='cereri', titlu='Requests · azi')},
                                     headers=self.h(token))
                self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
                m = self.client.get('/api/asistent', headers=self.h()).get_json()['fir'][-1]
                self.assertEqual(m['ref'], {'tip': 'stiri', 'id': 'cereri', 'titlu': 'Requests · azi', 'sursa': None, 'masina': None, 'mod': 'discuta'})

    def test_mesajul_asistentului_cu_ref_stiri(self):
        r = self.client.post('/api/asistent/fir', json={'cine': 'asistent', 'tip': 'info', 'text': 'Salut', 'ref': self.ref()}, headers=self.h(FULL))
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual(self.client.get('/api/asistent', headers=self.h()).get_json()['fir'][-1]['ref']['tip'], 'stiri')

    def test_stirea_din_editie_poarta_citatul(self):
        # v1.24: Ask Torq pe textul selectat intr-o stire din editie; fara citat, ref-ul ramane cum era (fara cheia `citat`)
        r = self.client.post('/api/asistent/fir', json={'text': 'Ce inseamna?', 'ref': self.ref(titlu='Zelenski la Bruxelles', citat='Zelenski')},
                             headers=self.h(DEVICE))
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        m = self.client.get('/api/asistent', headers=self.h()).get_json()['fir'][-1]
        self.assertEqual(m['ref']['citat'], 'Zelenski')
        self.assertEqual(m['ref']['titlu'], 'Zelenski la Bruxelles')
        for citat in ('', '   ', 'x' * 1001, 'cu\x00control', 5):
            with self.subTest(citat=str(citat)[:10]):
                r = self.client.post('/api/asistent/fir', json={'text': 'x', 'ref': self.ref(citat=citat)}, headers=self.h(DEVICE))
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))

    def test_ref_stiri_gresit_400(self):
        gresite = {'fara titlu': {'tip': 'stiri', 'id': SISTEM}, 'titlu gol': self.ref(titlu=''), 'titlu lung': self.ref(titlu='x' * 141),
                   'id gol': self.ref(id=''), 'id lung': self.ref(id='x' * 161), 'cu pagina': self.ref(pagina=3),
                   'tip necunoscut': self.ref(tip='stire')}
        for eticheta, ref in gresite.items():
            for token in (DEVICE, FULL):
                with self.subTest(eticheta, token=token):
                    r = self.client.post('/api/asistent/fir', json={'text': 'x', 'ref': ref}, headers=self.h(token))
                    self.assertEqual(r.status_code, 400, r.get_data(as_text=True))


class Rezultate(CuStiri):

    def posteaza(self, titlu, text='Primele titluri', sablon=SISTEM, ref=True, tip='rezultat', **camp):
        corp = {'cine': 'asistent', 'tip': tip, 'titlu': titlu, 'text': text, **camp}
        if ref:
            corp['ref'] = {'tip': 'stiri', 'id': sablon, 'titlu': titlu}
        r = self.client.post('/api/asistent/fir', json=corp, headers=self.h(FULL))
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['id']

    def rezultate(self, token=DEVICE, **q):
        r = self.client.get('/api/stiri/rezultate', query_string=q, headers=self.h(token))
        return self.ok(r)['rezultate']

    def test_fir_gol(self):
        self.assertEqual(self.rezultate(), [])

    def test_forma_unui_rezultat(self):
        id_ = self.posteaza('Reddit PLC, 10 dec', text='Trei titluri', sablon='reddit-plc', loc='activitate')
        self.assertEqual(self.rezultate(), [{'id': id_, 'at': '2026-12-10T08:00:00Z', 'titlu': 'Reddit PLC, 10 dec', 'text': 'Trei titluri',
                                              'has_detalii': False, 'sablon': 'reddit-plc', 'loc': 'activitate'}])

    def test_has_detalii(self):
        cu = self.posteaza('A', detalii='# Tot\nMarkdown')
        fara = self.posteaza('B')
        r = {x['id']: x['has_detalii'] for x in self.rezultate()}
        self.assertEqual(r, {cu: True, fara: False})

    def test_cele_mai_noi_intai(self):
        a = self.posteaza('Prima')
        self.acum += timedelta(hours=1)
        b = self.posteaza('A doua')
        self.acum += timedelta(hours=1)
        c = self.posteaza('A treia')
        self.assertEqual([x['id'] for x in self.rezultate()], [c, b, a])

    def test_filtrul_pe_sablon(self):
        a = self.posteaza('A', sablon='reddit-plc')
        b = self.posteaza('B', sablon='cerere-1')
        c = self.posteaza('C', sablon='reddit-plc')
        self.assertEqual([x['id'] for x in self.rezultate(sablon='reddit-plc')], [c, a])
        self.assertEqual([x['id'] for x in self.rezultate(sablon='cerere-1')], [b])
        self.assertEqual({x['id'] for x in self.rezultate()}, {a, b, c}, 'fara filtru: toate sabloanele si cererile')
        self.assertEqual(self.rezultate(sablon='nu-exista'), [])

    def test_doar_mesajele_rezultat_ale_asistentului_cu_ref_stiri(self):
        bun = self.posteaza('Bun')
        self.posteaza('Info cu ref', tip='info')                                            # alt tip
        self.client.post('/api/asistent/fir', json={'cine': 'asistent', 'tip': 'rezultat', 'titlu': 'Alt ref', 'text': 'x',
                                                    'ref': {'tip': 'task', 'id': 't1', 'titlu': 'Alt ref'}}, headers=self.h(FULL))
        self.client.post('/api/asistent/fir', json={'cine': 'asistent', 'tip': 'rezultat', 'titlu': 'Fara ref', 'text': 'x'}, headers=self.h(FULL))
        self.client.post('/api/asistent/fir', json={'text': 'Mesajul lui Ion, cu ref', 'ref': {'tip': 'stiri', 'id': SISTEM, 'titlu': 'X'}},
                         headers=self.h(DEVICE))
        self.assertEqual([x['id'] for x in self.rezultate()], [bun])

    def test_rezultatele_vechi_fara_ref_cu_titlul_stirile_zilei(self):
        vechi = self.posteaza('Știrile zilei, 8 dec', ref=False)
        self.posteaza('Știrile săptămânii, 8 dec', ref=False)                                # alt titlu
        self.posteaza('știrile zilei, 8 dec', ref=False)                                     # prefixul e exact
        noul = self.posteaza('Știrile zilei, 10 dec')
        x = {r['id']: r for r in self.rezultate()}
        self.assertEqual(set(x), {vechi, noul})
        self.assertEqual(x[vechi]['sablon'], SISTEM)
        self.assertEqual(self.rezultate(sablon=SISTEM)[-1]['id'], vechi)
        self.assertEqual(self.rezultate(sablon='reddit-plc'), [])

    def test_titlurile_proba_nu_intra(self):
        self.posteaza('Știrile zilei, 8 dec (probă)', ref=False)
        self.posteaza('Știrile zilei, 9 dec (probă)')
        self.posteaza('Reddit PLC, 9 dec (probă)', sablon='reddit-plc')
        ok = self.posteaza('Știrile zilei, 10 dec')
        self.assertEqual([x['id'] for x in self.rezultate()], [ok])

    def test_fereastra_de_zile(self):
        vechi = self.posteaza('Vechi')
        self.acum += timedelta(days=15)
        nou = self.posteaza('Nou')
        self.assertEqual([x['id'] for x in self.rezultate()], [nou], '14 de zile implicit')
        self.assertEqual([x['id'] for x in self.rezultate(zile=14)], [nou])
        self.assertEqual([x['id'] for x in self.rezultate(zile=16)], [nou, vechi])
        self.assertEqual([x['id'] for x in self.rezultate(zile=60)], [nou, vechi])
        self.acum += timedelta(days=46)                                                      # `vechi` are acum 61 de zile
        self.assertEqual([x['id'] for x in self.rezultate(zile=60)], [nou])

    def test_zile_gresit_400(self):
        for zile in ('0', '61', '-1', 'x', '', '1.5', '1000'):
            with self.subTest(zile):
                r = self.client.get('/api/stiri/rezultate', query_string={'zile': zile}, headers=self.h())
                self.assertEqual(r.status_code, 400)
        for zile in ('1', '60'):
            self.assertEqual(self.client.get('/api/stiri/rezultate', query_string={'zile': zile}, headers=self.h()).status_code, 200)

    def test_sablon_gresit_400(self):
        for sablon in ('A', 'x' * 41, 'a b', ''):
            with self.subTest(sablon):
                r = self.client.get('/api/stiri/rezultate', query_string={'sablon': sablon}, headers=self.h())
                self.assertEqual(r.status_code, 400)

    def test_loc_cand_lipseste_e_chat(self):
        id_ = self.posteaza('Fara loc explicit')
        loc = self.rezultate()[0]['loc']
        self.assertIn(loc, ('chat', 'activitate', 'lucru', 'sistem', 'idei'))
        self.assertEqual(loc, next(m for m in self.client.get('/api/asistent', headers=self.h()).get_json()['fir'] if m['id'] == id_)['loc'])

    def test_ruta_nu_scrie_in_fir(self):
        self.posteaza('A')
        with asistent_fir.citire() as conn:
            inainte = asistent_fir.toate(conn)
        self.rezultate()
        with asistent_fir.citire() as conn:
            self.assertEqual(asistent_fir.toate(conn), inainte)


if __name__ == '__main__':
    unittest.main()


class Sursele_cu_grup_si_oprire(CuStiri):
    """Sursele editiei (2026-12-13): `nume`, `grup`, `oprita` optionale; o sursa fara ele ramane exact cum era."""

    def put(self, surse):
        return self.client.put('/api/stiri/sabloane/' + SISTEM, headers=self.h(), json={'surse': surse})

    def test_campurile_noi_se_pastreaza(self):
        x = self.ok(self.put([{'tip': 'rss', 'valoare': 'https://zdg.md/feed', 'nume': ' Ziarul de Gardă ', 'grup': 'Moldova', 'oprita': True},
                              {'tip': 'reddit', 'valoare': 'PLC', 'grup': 'Domeniu', 'oprita': False}]))
        self.assertEqual(x['surse'], [{'tip': 'rss', 'valoare': 'https://zdg.md/feed', 'nume': 'Ziarul de Gardă', 'grup': 'Moldova', 'oprita': True},
                                      {'tip': 'reddit', 'valoare': 'PLC', 'grup': 'Domeniu'}])

    def test_sursa_veche_nu_capata_chei(self):
        x = self.ok(self.put([{'tip': 'rss', 'valoare': 'https://zdg.md/feed'}]))
        self.assertEqual(x['surse'], [{'tip': 'rss', 'valoare': 'https://zdg.md/feed'}])

    def test_corp_gresit_400(self):
        for surse in ([{'tip': 'rss', 'valoare': 'https://a.md/feed', 'oprita': 'da'}],
                      [{'tip': 'rss', 'valoare': 'https://a.md/feed', 'grup': ''}],
                      [{'tip': 'rss', 'valoare': 'https://a.md/feed', 'grup': 'x' * 41}],
                      [{'tip': 'rss', 'valoare': 'https://a.md/feed', 'alt': 1}],
                      [{'tip': 'rss', 'valoare': 'https://a.md/feed'}, {'tip': 'rss', 'valoare': 'https://A.md/feed'}]):
            with self.subTest(surse=surse):
                self.assertEqual(self.put(surse).status_code, 400)
        self.assertEqual(self.un(SISTEM)['surse'], [], 'un 400 nu scrie nimic')

    def test_si_un_sablon_obisnuit_le_primeste(self):
        x = self.ok(self.creeaza(surse=[{'tip': 'rss', 'valoare': 'https://a.md/feed', 'grup': 'G'}]), 201)
        self.assertEqual(x['surse'], [{'tip': 'rss', 'valoare': 'https://a.md/feed', 'grup': 'G'}])


class Starea_surselor(CuStiri):
    """`PUT .../rulare` cu `surse`: starea fiecarei surse ramane in `rulare.surse` peste rulari, cu `ultima_ok`."""

    def rulare(self, corp):
        return self.client.put('/api/stiri/sabloane/%s/rulare' % SISTEM, json=corp, headers=self.h(FULL))

    def test_ultima_ok_ramane_cand_sursa_pica(self):
        self.ok(self.rulare({'stare': 'gata', 'surse': [{'valoare': 'https://a.md/feed', 'ok': True, 'articole': 14},
                                                        {'valoare': 'https://b.md/feed', 'ok': False, 'eroare': 'HTTP 503'}]}))
        primul = stiri._z(self.acum)
        self.acum = self.acum + timedelta(days=1)
        doi = stiri._z(self.acum)
        x = self.ok(self.rulare({'stare': 'gata', 'surse': [{'valoare': 'https://a.md/feed', 'ok': False, 'eroare': 'timeout'}]}))
        s = x['rulare']['surse']
        self.assertEqual(s['https://a.md/feed'], {'la': doi, 'ok': False, 'articole': None, 'eroare': 'timeout', 'ultima_ok': primul})
        self.assertEqual(s['https://b.md/feed'], {'la': primul, 'ok': False, 'articole': None, 'eroare': 'HTTP 503', 'ultima_ok': None})

    def test_o_rulare_fara_raport_si_ruleaza_nu_sterg_starea(self):
        self.ok(self.rulare({'stare': 'gata', 'surse': [{'valoare': 'https://a.md/feed', 'ok': True, 'articole': 3}]}))
        self.ok(self.rulare({'stare': 'lucreaza', 'masina': 'laptop-server'}))
        self.assertIn('https://a.md/feed', self.un(SISTEM)['rulare']['surse'])
        self.ok(self.client.put('/api/stiri/sabloane/%s/rulare' % SISTEM, json={'stare': 'gata'}, headers=self.h(FULL)))
        self.ok(self.client.post('/api/stiri/sabloane/%s/ruleaza' % SISTEM, headers=self.h(DEVICE)))
        x = self.un(SISTEM)['rulare']
        self.assertEqual(x['stare'], 'asteapta')
        self.assertEqual(x['surse']['https://a.md/feed']['articole'], 3)

    def test_raport_gresit_400_nu_scrie(self):
        for surse in ([{'valoare': 'https://a.md/feed'}], [{'valoare': 'https://a.md/feed', 'ok': 'da'}],
                      [{'valoare': 'https://a.md/feed', 'ok': True, 'articole': -1}], 'x'):
            with self.subTest(surse=surse):
                self.assertEqual(self.rulare({'stare': 'gata', 'surse': surse}).status_code, 400)
        self.assertEqual(self.un(SISTEM)['rulare'], {})

    def test_inexistent_404(self):
        r = self.client.put('/api/stiri/sabloane/nu-exista/rulare', json={'stare': 'gata'}, headers=self.h(FULL))
        self.assertEqual(r.status_code, 404)
