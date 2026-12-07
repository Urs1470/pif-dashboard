"""Regulile „Always allowed” si faptele automate din System (contractul `/api/sistem` v1.4, aditiv): cheia `reguli` din snapshot-ul sursei `server`,
`la` si `anulare` pe elementele din `automat[]`, si decizia `regula:<slug>` cu optiunile fixe `opreste` / `porneste`.

Ce se pazeste, tacut daca se strica:
  - `reguli` se accepta doar de la `server` (alta sursa: 400), cu campurile exacte, slug a-z0-9- (<= 40, unic), cel mult 20; un camp in plus, un tip
    gresit sau o limita depasita dau 400 cu calea campului si snapshot-ul curent ramane neatins; `GET /api/sistem` o da la nivelul de sus (`null` fara ea);
  - `automat[]` poate purta `la` (ISO Z) si `anulare` (<= 200 de caractere), in plus fata de `ce`, `stare`, `detaliu`; un element fara ele ramane valid,
    iar vederea le da mai departe neatinse; un snapshot scris de contractul vechi (fara `reguli`, fara `la`) ramane valid;
  - o decizie `regula:<slug>` cu `opreste` sau `porneste` se accepta doar pentru un slug aflat acum in `reguli` al serverului (inexistent: 409; slug gresit,
    optiune necunoscuta, nota peste 400 de caractere sau cu caractere de control: 400), ajunge la sursa `server` si merge pe acelasi drum ca restul
    (`/decizii`, `/preluat`, `/consumat`, `/anulare`), cu eticheta optiunii si titlul regulii in istoric;
  - tokenul lipsa da 401, cel de dispozitiv poate decide (butonul din Torqa) dar nu poate trimite snapshot-ul.
Date inventate.
"""

import os
from datetime import datetime, timezone

from _aplicatia import DEVICE, FULL, CuAplicatia
from blueprints import sistem
from test_sistem import corp

ACUM = datetime(2026, 12, 7, 8, 12, 0, tzinfo=timezone.utc)


def regula(slug='citeste-wiki', **camp):
    base = {'id': slug, 'titlu': 'Read the wiki', 'zona': 'vault', 'activa': True, 'folosita': 14,
            'de_la': '2026-11-02', 'ultima': '2026-12-06T21:14:09Z'}
    base.update(camp)
    return base


def reguli(*lista):
    return list(lista) or [regula(), regula('ruleaza-teste', titlu='Run the tests', zona='dev', activa=False, folosita=0, de_la=None, ultima=None)]


def server(**camp):
    return corp('server', reguli=reguli(), generat='2026-12-07T08:00:00Z', **camp)


class Baza(CuAplicatia):

    def setUp(self):
        super().setUp()
        self.dir = os.path.join(self.dir_temp(), 'sistem')
        self.patch(sistem, 'DIR_SISTEM', self.dir)
        self.patch(sistem, '_acum', lambda: ACUM)

    def pune(self, cuprins, sursa='server', token=FULL):
        return self.client.put('/api/sistem/sursa/' + sursa, json=cuprins, headers=self.bearer(token) if token else {})

    def pune_ok(self, cuprins, sursa='server'):
        r = self.pune(cuprins, sursa)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

    def citeste(self, token=FULL):
        r = self.client.get('/api/sistem', headers=self.bearer(token))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def decide(self, id_, optiune, token=FULL, **camp):
        return self.client.post('/api/sistem/decizie', json={'id': id_, 'optiune': optiune, **camp},
                                headers=self.bearer(token) if token else {})

    def decizii(self, token=FULL, **q):
        r = self.client.get('/api/sistem/decizii', query_string=q, headers=self.bearer(token))
        self.assertEqual(r.status_code, 200)
        return r.get_json()['decizii']


class ReguliInSnapshot(Baza):

    def test_reguli_se_pastreaza_si_ies_la_nivelul_de_sus(self):
        self.pune_ok(server())
        j = self.citeste()
        self.assertEqual(j['reguli'], reguli())
        self.assertIs(j['reguli'][0]['activa'], True)
        self.assertIsNone(j['reguli'][1]['de_la'])
        self.assertEqual(self.citeste(DEVICE)['reguli'], reguli(), 'si dispozitivul le citeste')

    def test_fara_reguli_e_null_si_snapshot_vechi_ramane_valid(self):
        self.assertIsNone(self.citeste()['reguli'])
        self.pune_ok(corp('server'))
        self.assertIsNone(self.citeste()['reguli'])
        self.pune_ok(corp('pc-job'), 'pc-job')
        self.assertIsNone(self.citeste()['reguli'])

    def test_lista_goala_e_valida_si_nu_e_null(self):
        self.pune_ok(corp('server', reguli=[]))
        self.assertEqual(self.citeste()['reguli'], [])

    def test_reguli_vin_doar_de_la_server(self):
        for sursa in ('pc-job', 'ionpc'):
            r = self.pune(corp(sursa, reguli=reguli()), sursa)
            self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
            self.assertIn('reguli', r.get_json()['error'])
        self.assertIsNone(self.citeste()['reguli'])

    def test_reguli_de_la_alt_server_nu_acopera_regulile_serverului(self):
        self.pune_ok(server())
        self.pune_ok(corp('pc-job'), 'pc-job')
        self.assertEqual([r['id'] for r in self.citeste()['reguli']], ['citeste-wiki', 'ruleaza-teste'])

    def test_un_snapshot_nou_al_serverului_fara_reguli_le_scoate(self):
        self.pune_ok(server())
        self.pune_ok(corp('server', generat='2026-12-07T08:05:00Z'))
        self.assertIsNone(self.citeste()['reguli'])

    def test_continutul_in_afara_contractului_da_400_si_snapshotul_ramane(self):
        self.pune_ok(server())
        bun = regula()
        rele = {
            'null': None,
            'nu-i lista': {'id': 'a'},
            'text': 'x',
            'element nu-i obiect': ['x'],
            'element gol': [{}],
            'camp in plus': [dict(bun, x=1)],
            'lipseste id': [{k: v for k, v in bun.items() if k != 'id'}],
            'lipseste titlu': [{k: v for k, v in bun.items() if k != 'titlu'}],
            'lipseste zona': [{k: v for k, v in bun.items() if k != 'zona'}],
            'lipseste activa': [{k: v for k, v in bun.items() if k != 'activa'}],
            'lipseste folosita': [{k: v for k, v in bun.items() if k != 'folosita'}],
            'lipseste de_la': [{k: v for k, v in bun.items() if k != 'de_la'}],
            'lipseste ultima': [{k: v for k, v in bun.items() if k != 'ultima'}],
            'id cu majuscule': [regula('Citeste')],
            'id cu underscore': [regula('citeste_wiki')],
            'id cu spatiu': [regula('citeste wiki')],
            'id cu - la inceput': [regula('-citeste')],
            'id cu diacritice': [regula('citește')],
            'id gol': [regula('')],
            'id 41': [regula('a' * 41)],
            'id numar': [dict(bun, id=7)],
            'id duplicat': [bun, dict(bun, titlu='Alta')],
            'titlu gol': [dict(bun, titlu='')],
            'titlu doar spatii': [dict(bun, titlu='   ')],
            'titlu 81': [dict(bun, titlu='t' * 81)],
            'titlu numar': [dict(bun, titlu=3)],
            'zona goala': [dict(bun, zona='')],
            'zona 21': [dict(bun, zona='z' * 21)],
            'activa text': [dict(bun, activa='true')],
            'activa numar': [dict(bun, activa=1)],
            'activa null': [dict(bun, activa=None)],
            'folosita negativ': [dict(bun, folosita=-1)],
            'folosita float': [dict(bun, folosita=1.5)],
            'folosita text': [dict(bun, folosita='3')],
            'folosita bool': [dict(bun, folosita=True)],
            'folosita null': [dict(bun, folosita=None)],
            'de_la format romanesc': [dict(bun, de_la='02.11.2026')],
            'de_la zi inexistenta': [dict(bun, de_la='2026-02-30')],
            'de_la cu ora': [dict(bun, de_la='2026-11-02T10:00:00Z')],
            'de_la numar': [dict(bun, de_la=20261102)],
            'ultima fara Z': [dict(bun, ultima='2026-12-06T21:14:09')],
            'ultima cu offset': [dict(bun, ultima='2026-12-06T21:14:09+00:00')],
            'ultima cu fractiuni': [dict(bun, ultima='2026-12-06T21:14:09.5Z')],
            'ultima doar data': [dict(bun, ultima='2026-12-06')],
            'ultima numar': [dict(bun, ultima=1)],
            '21 de reguli': [regula('r%d' % i) for i in range(21)],
        }
        for nume, valoare in rele.items():
            with self.subTest(nume):
                r = self.pune(corp('server', reguli=valoare, generat='2026-12-07T09:00:00Z'))
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn('reguli', r.get_json()['error'])
        self.assertEqual(self.citeste()['reguli'], reguli(), 'snapshotul bun a ramas')

    def test_cele_20_de_reguli_si_limitele_de_text_trec(self):
        lista = [regula('r%d' % i) for i in range(19)] + [regula('a' * 40, titlu='t' * 80, zona='z' * 20, folosita=10 ** 9)]
        self.pune_ok(corp('server', reguli=lista))
        self.assertEqual(self.citeste()['reguli'], lista)

    def test_slug_cu_cifre_si_cratime_trece(self):
        for minut, slug in enumerate(('0', 'a', '9-a', 'bash-git-status', 'a1-b2-c3')):
            with self.subTest(slug):
                self.pune_ok(corp('server', reguli=[regula(slug)], generat='2026-12-07T09:%02d:00Z' % minut))
                self.assertEqual(self.citeste()['reguli'][0]['id'], slug)

    def test_tokenuri(self):
        self.assertEqual(self.pune(server(), token=None).status_code, 401)
        self.assertEqual(self.pune(server(), token=DEVICE).status_code, 401, 'dispozitivul nu trimite snapshot-uri')
        self.assertIsNone(self.citeste()['reguli'])
        self.assertEqual(self.client.get('/api/sistem').status_code, 401)


class AutomatCuLaSiAnulare(Baza):

    def test_elementul_cu_la_si_anulare_se_da_mai_departe_neschimbat(self):
        el = {'ce': 'Rule added: Read the wiki', 'stare': 'ok', 'detaliu': 'zone vault', 'la': '2026-12-06T21:14:09Z',
              'anulare': 'Turn it off in System, or delete the line from the settings file.'}
        self.pune_ok(corp('server', automat=[el]))
        self.assertEqual(self.citeste()['automat'], [dict(el, sursa='server')])

    def test_elementul_vechi_fara_la_si_anulare_ramane_valid_si_nu_primeste_chei(self):
        vechi = {'ce': 'Nightly loop', 'stare': 'ok', 'detaliu': '02:30'}
        self.pune_ok(corp('server', automat=[vechi]))
        self.assertEqual(self.citeste()['automat'], [dict(vechi, sursa='server')])

    def test_amestec_in_aceeasi_lista(self):
        a = {'ce': 'A', 'stare': 'ok', 'detaliu': ''}
        b = {'ce': 'B', 'stare': 'warn', 'detaliu': 'x', 'la': '2026-12-07T07:00:00Z'}
        c = {'ce': 'C', 'stare': 'fail', 'detaliu': 'y', 'anulare': 'Re-run it.'}
        self.pune_ok(corp('pc-job', automat=[a, b, c]), 'pc-job')
        self.assertEqual(self.citeste()['automat'], [dict(x, sursa='pc-job') for x in (a, b, c)])

    def test_la_si_anulare_la_limita(self):
        self.pune_ok(corp('server', automat=[{'ce': 'x', 'stare': 'ok', 'detaliu': '', 'la': '2026-12-07T00:00:00Z', 'anulare': 'a' * 200}]))
        self.pune_ok(corp('server', generat='2026-12-07T08:01:00Z',
                          automat=[{'ce': 'x', 'stare': 'ok', 'detaliu': '', 'anulare': ''}]))

    def test_valori_invalide_dau_400_cu_calea_campului(self):
        baza = {'ce': 'x', 'stare': 'ok', 'detaliu': ''}
        rele = (('la', None), ('la', ''), ('la', '2026-12-07'), ('la', '2026-12-07T07:00:00'), ('la', '2026-12-07T07:00:00+02:00'),
                ('la', '2026-12-07T07:00:00.5Z'), ('la', 7), ('la', '2026-13-07T07:00:00Z'),
                ('anulare', 'a' * 201), ('anulare', 5), ('anulare', None), ('anulare', ['x']), ('anulare', True))
        for camp, valoare in rele:
            with self.subTest(camp=camp, valoare=valoare):
                r = self.pune(corp('pc-job', automat=[dict(baza, **{camp: valoare})]), 'pc-job')
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn('automat[0].%s' % camp, r.get_json()['error'])
        r = self.pune(corp('pc-job', automat=[dict(baza, extra=1)]), 'pc-job')
        self.assertEqual(r.status_code, 400)
        self.assertIn('automat[0].extra', r.get_json()['error'])
        self.assertEqual(self.citeste()['automat'], [], 'nimic nu s-a scris')

    def test_automat_ramane_pe_lista_veche_de_campuri_obligatorii(self):
        for camp in ('ce', 'stare', 'detaliu'):
            with self.subTest(camp):
                el = {'ce': 'x', 'stare': 'ok', 'detaliu': ''}
                del el[camp]
                self.assertEqual(self.pune(corp('pc-job', automat=[el]), 'pc-job').status_code, 400)


class DecizieRegula(Baza):

    def test_opreste_si_porneste_se_accepta_pentru_o_regula_existenta(self):
        self.pune_ok(server())
        for optiune in ('opreste', 'porneste'):
            with self.subTest(optiune):
                r = self.decide('regula:citeste-wiki', optiune)
                self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
                self.assertTrue(r.get_json()['ok'])
        r = self.decide('regula:ruleaza-teste', 'porneste', text='De acum are voie.')
        self.assertEqual(r.status_code, 201)

    def test_decizia_merge_la_sursa_server_pe_acelasi_drum(self):
        self.pune_ok(server())
        uid = self.decide('regula:citeste-wiki', 'opreste', text='prea larga', token=DEVICE).get_json()['uid']
        in_asteptare = self.decizii(sursa='server')
        self.assertEqual([(d['uid'], d['id'], d['optiune'], d['sursa'], d['text'], d['de_la']) for d in in_asteptare],
                         [(uid, 'regula:citeste-wiki', 'opreste', 'server', 'prea larga', 'dispozitiv')])
        self.assertEqual(in_asteptare[0]['label'], 'Turn off')
        self.assertEqual(self.decizii(sursa='pc-job'), [])
        self.assertEqual(self.client.get('/api/sistem/decizii', headers=self.bearer(DEVICE)).status_code, 401, 'dispozitivul nu citeste comenzile')
        # preluata, apoi consumata (cum o face consumatorul de pe server)
        r = self.client.post('/api/sistem/decizii/%s/preluat' % uid, json={}, headers=self.bearer(FULL))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        r = self.client.post('/api/sistem/decizii/%s/consumat' % uid, json={'rezultat': 'rule turned off', 'stare': 'ok'}, headers=self.bearer(FULL))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(self.decizii(), [])
        ist = self.citeste()['istoric'][0]
        self.assertEqual((ist['id'], ist['optiune'], ist['label'], ist['sursa'], ist['rezultat'], ist['stare']),
                         ('regula:citeste-wiki', 'opreste', 'Turn off', 'server', 'rule turned off', 'ok'))
        self.assertEqual(ist['titlu'], 'citeste-wiki · Read the wiki')

    def test_anulare_cat_nu_e_preluata(self):
        self.pune_ok(server())
        uid = self.decide('regula:citeste-wiki', 'opreste', token=DEVICE).get_json()['uid']
        r = self.client.post('/api/sistem/decizie/%s/anulare' % uid, json={}, headers=self.bearer(DEVICE))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(self.decizii(), [])
        ist = self.citeste()['istoric'][0]
        self.assertIsNotNone(ist['anulat'])

    def test_retrimiterea_inlocuieste_decizia_in_asteptare(self):
        self.pune_ok(server())
        self.decide('regula:citeste-wiki', 'opreste')
        self.decide('regula:citeste-wiki', 'porneste')
        d = self.decizii()
        self.assertEqual([(x['id'], x['optiune']) for x in d], [('regula:citeste-wiki', 'porneste')])

    def test_o_regula_inexistenta_da_409(self):
        self.assertEqual(self.decide('regula:citeste-wiki', 'opreste').status_code, 409, 'fara snapshot')
        self.pune_ok(corp('server'))
        self.assertEqual(self.decide('regula:citeste-wiki', 'opreste').status_code, 409, 'snapshot fara reguli')
        self.pune_ok(corp('server', reguli=reguli(), generat='2026-12-07T08:30:00Z'))
        self.assertEqual(self.decide('regula:alta-regula', 'opreste').status_code, 409)
        self.assertEqual(self.decide('regula:citeste-wiki', 'opreste').status_code, 201)
        self.assertEqual(len(self.decizii()), 1)

    def test_regula_dintr_o_alta_sursa_nu_se_gaseste(self):
        self.pune_ok(corp('pc-job', {'id': 'regula:citeste-wiki', 'grup': 'review', 'titlu': 't', 'motiv': '', 'etichete': [],
                                     'optiuni': [{'id': 'opreste', 'label': 'Off', 'stil': 'filled'}]}), 'pc-job')
        self.assertEqual(self.decide('regula:citeste-wiki', 'opreste').status_code, 409,
                         'un item obisnuit cu acelasi id nu da optiunile regulii si nici nu e o regula')
        self.assertEqual(self.decizii(), [])

    def test_regula_scoasa_din_snapshot_nu_se_mai_poate_decide(self):
        self.pune_ok(server())
        self.pune_ok(corp('server', reguli=[regula('ruleaza-teste')], generat='2026-12-07T08:20:00Z'))
        self.assertEqual(self.decide('regula:citeste-wiki', 'opreste').status_code, 409)
        self.assertEqual(self.decide('regula:ruleaza-teste', 'opreste').status_code, 201)

    def test_optiuni_necunoscute_si_id_gresit_dau_400(self):
        self.pune_ok(server())
        for id_, optiune in (('regula:citeste-wiki', 'aprob'), ('regula:citeste-wiki', 'inchide-respins'), ('regula:citeste-wiki', 'Opreste'),
                             ('regula:citeste-wiki', 'opreste '), ('regula:citeste-wiki', ''), ('regula:citeste-wiki', 'claude'),
                             ('regula:', 'opreste'), ('regula:Citeste-Wiki', 'opreste'), ('regula:citeste_wiki', 'opreste'),
                             ('regula:citeste wiki', 'opreste'), ('regula:' + 'a' * 41, 'opreste'), ('regula:-citeste', 'opreste'),
                             ('regula:citeste-wiki ', 'opreste'), ('regula:regula:citeste-wiki', 'opreste'), ('regula: citeste-wiki', 'opreste')):
            with self.subTest(id_=id_, optiune=optiune):
                self.assertEqual(self.decide(id_, optiune).status_code, 400)
        self.assertEqual(self.decizii(), [])

    def test_nota_cel_mult_400_de_caractere_si_fara_caractere_de_control(self):
        self.pune_ok(server())
        self.assertEqual(self.decide('regula:citeste-wiki', 'opreste', text='n' * 400).status_code, 201)
        r = self.decide('regula:citeste-wiki', 'opreste', text='n' * 401)
        self.assertEqual(r.status_code, 400)
        self.assertIn('corpul.text', r.get_json()['error'])
        for rau in ('a\x00b', 'a\nb', 'a\tb', 'a\rb', 'a\x7fb'):
            with self.subTest(repr(rau)):
                r = self.decide('regula:ruleaza-teste', 'porneste', text=rau)
                self.assertEqual(r.status_code, 400, 'textul ajunge pe linia de comanda a consumatorului')
                self.assertIn('corpul.text', r.get_json()['error'])
        self.assertEqual([d['id'] for d in self.decizii()], ['regula:citeste-wiki'])

    def test_clientul_nu_poate_trimite_comenzi_prin_regula(self):
        self.pune_ok(server())
        r = self.client.post('/api/sistem/decizie', json={'id': 'regula:citeste-wiki', 'optiune': 'opreste', 'comanda': 'rm -rf /'},
                             headers=self.bearer(FULL))
        self.assertEqual(r.status_code, 400)
        self.assertIn('corpul.comanda', r.get_json()['error'])

    def test_fara_token_401_si_dispozitivul_poate_decide(self):
        self.pune_ok(server())
        self.assertEqual(self.decide('regula:citeste-wiki', 'opreste', token=None).status_code, 401)
        self.assertEqual(self.decide('regula:citeste-wiki', 'opreste', token=DEVICE).status_code, 201)

    def test_regula_nu_dispare_din_vedere_cat_decizia_e_in_asteptare(self):
        """Spre deosebire de backlog, o regula ramane in `reguli` (cu aceleasi chei) pana vine snapshot-ul urmator al serverului."""
        self.pune_ok(server())
        self.decide('regula:citeste-wiki', 'opreste')
        self.assertEqual([r['id'] for r in self.citeste()['reguli']], ['citeste-wiki', 'ruleaza-teste'])
        self.assertEqual([set(r) for r in self.citeste()['reguli']], [set(regula())] * 2)


class ActivaCatDecizieEInAsteptare(Baza):
    """`reguli[].activa` din GET arata decizia `regula:<slug>` inca in asteptare (executorii o aplica pe loc, snapshot-ul se schimba la fold)."""

    def activa(self):
        return {r['id']: r['activa'] for r in self.citeste()['reguli']}

    def test_opreste_in_asteptare_da_activa_false(self):
        self.pune_ok(server())
        self.assertEqual(self.activa(), {'citeste-wiki': True, 'ruleaza-teste': False})
        self.decide('regula:citeste-wiki', 'opreste')
        self.assertEqual(self.activa(), {'citeste-wiki': False, 'ruleaza-teste': False})

    def test_porneste_in_asteptare_peste_o_regula_oprita_da_true(self):
        self.pune_ok(server())
        self.decide('regula:ruleaza-teste', 'porneste')
        self.assertEqual(self.activa(), {'citeste-wiki': True, 'ruleaza-teste': True})

    def test_ultima_decizie_castiga(self):
        self.pune_ok(server())
        self.decide('regula:citeste-wiki', 'opreste')
        self.decide('regula:citeste-wiki', 'porneste')
        self.assertEqual(self.activa()['citeste-wiki'], True)

    def test_decizie_anulata_nu_schimba_nimic(self):
        self.pune_ok(server())
        uid = self.decide('regula:citeste-wiki', 'opreste').get_json()['uid']
        self.assertIs(self.activa()['citeste-wiki'], False)
        r = self.client.post('/api/sistem/decizie/%s/anulare' % uid, json={}, headers=self.bearer(FULL))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.citeste()['reguli'], reguli())

    def test_decizie_consumata_nu_schimba_nimic(self):
        self.pune_ok(server())
        uid = self.decide('regula:citeste-wiki', 'opreste').get_json()['uid']
        r = self.client.post('/api/sistem/decizii/%s/consumat' % uid, json={'rezultat': 'done', 'stare': 'ok'}, headers=self.bearer(FULL))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.citeste()['reguli'], reguli(), 'de acum conteaza snapshot-ul')

    def test_regula_fara_decizie_ramane_neschimbata_si_cheile_la_fel(self):
        self.pune_ok(server())
        self.decide('regula:citeste-wiki', 'opreste')
        j = self.citeste()['reguli']
        self.assertEqual(j[1], reguli()[1])
        self.assertEqual(set(j[0]), {'id', 'titlu', 'zona', 'activa', 'folosita', 'de_la', 'ultima'})
        self.assertEqual({k: v for k, v in j[0].items() if k != 'activa'}, {k: v for k, v in reguli()[0].items() if k != 'activa'})

    def test_decizia_altui_item_nu_atinge_regulile(self):
        item = {'id': 'x:1', 'grup': 'decide', 'titlu': 't', 'motiv': '', 'etichete': [],
                'optiuni': [{'id': 'aprob', 'label': 'Approve', 'stil': 'filled'}]}
        self.pune_ok(corp('server', item, reguli=reguli()))
        self.decide('x:1', 'aprob')
        self.assertEqual(self.citeste()['reguli'], reguli())

    def test_snapshot_fara_reguli_ramane_null(self):
        self.pune_ok(corp('server'))
        self.assertIsNone(self.citeste()['reguli'])
        self.assertEqual(self.decide('regula:citeste-wiki', 'opreste').status_code, 409)
        self.assertIsNone(self.citeste()['reguli'])

    def test_snapshotul_stocat_ramane_neatins(self):
        self.pune_ok(server())
        self.decide('regula:citeste-wiki', 'opreste')
        self.citeste()
        sursa = sistem._citeste_snapshot('server')
        self.assertEqual(sursa['reguli'], reguli(), 'pe disc ramane `activa: true`')
        surse = sistem._surse()
        din_vedere = sistem._reguli_vedere(surse, {'regula:citeste-wiki': {'optiune': 'opreste'}})
        self.assertIs(din_vedere[0]['activa'], False)
        self.assertIs(dict(surse)['server']['reguli'][0]['activa'], True, 'copie, nu mutare pe loc')
        self.assertIsNot(din_vedere[0], dict(surse)['server']['reguli'][0])


    def test_decizia_pe_item_obisnuit_si_pe_backlog_merge_ca_inainte(self):
        item = {'id': 'x:1', 'grup': 'decide', 'titlu': 't', 'motiv': '', 'etichete': [],
                'optiuni': [{'id': 'aprob', 'label': 'Approve', 'stil': 'filled'}]}
        self.pune_ok(corp('server', item, reguli=reguli()))
        self.assertEqual(self.decide('x:1', 'aprob').status_code, 201)
        self.assertEqual(self.decide('x:1', 'opreste').status_code, 409)
        self.assertEqual(self.decide('backlog:E-1', 'inchide-respins').status_code, 409)
