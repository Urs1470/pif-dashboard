"""Marcajele generice (v54): `/api/marcaje/<tip>` si `/api/marcaje/<tip>/lot`.

Primul tip e `vault-pin` (notele fixate in cititorul de vault din Torqa): telefonul si PC-ul arata aceleasi fixari. Tokenul de dispozitiv al Torqa si cel
de masina pot amandoua scrie, ca la `citite`. Ceasul testului sta la ACUM (`self.acum`) si il muta testul. Decizia: docs/decizii/2026-12-11-marcaje-generice.md.
"""

import json
import sqlite3
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from _aplicatia import DEVICE, FULL, CuAplicatia
from blueprints import marcaje

ACUM = datetime(2026, 12, 11, 9, 0, 0, 123000, tzinfo=timezone.utc)
TIP = 'vault-pin'
C1 = 'wiki/job/abb-acs880/commissioning.md'
C2 = 'wiki/personal/Tehnologie/Fedora_44_Post_Install.md'
C3 = 'notes/atomic/Română_și_Ștefan-v2.md'


class CuMarcaje(CuAplicatia):

    def setUp(self):
        super().setUp()
        self.acum = ACUM
        self.patch(marcaje, '_acum', lambda: self.acum)
        self.patch(self.app_module, 'RATE_LIMIT', 100000)
        self.sql('DELETE FROM marcaje')

    def sql(self, interogare, *argumente):
        c = sqlite3.connect(self.db)
        try:
            c.row_factory = sqlite3.Row
            rez = c.execute(interogare, argumente).fetchall()
            c.commit()
            return rez
        finally:
            c.close()

    def h(self, token=DEVICE):
        return self.bearer(token) if token else {}

    def ok(self, r, cod=200):
        self.assertEqual(r.status_code, cod, r.get_data(as_text=True))
        return r.get_json()

    def url(self, tip=TIP, coada=''):
        return '/api/marcaje/%s%s' % (tip, coada)

    def lista(self, tip=TIP, token=DEVICE):
        return self.ok(self.client.get(self.url(tip), headers=self.h(token)))

    def chei(self, tip=TIP):
        return [m['cheie'] for m in self.lista(tip)['marcaje']]

    def pune(self, cheie, tip=TIP, token=DEVICE, **extra):
        return self.client.put(self.url(tip), json={'cheie': cheie, **extra}, headers=self.h(token))

    def lot(self, chei, tip=TIP, token=DEVICE, **extra):
        return self.client.post(self.url(tip, '/lot'), json={'chei': chei, **extra}, headers=self.h(token))

    def numar(self):
        return self.sql('SELECT COUNT(*) FROM marcaje')[0][0]

    def eroare(self, r, cod_http, cod):
        self.assertEqual(r.status_code, cod_http, r.get_data(as_text=True))
        corp = r.get_json()
        self.assertEqual(corp['code'], cod, corp)
        self.assertIsInstance(corp['error'], str)
        return corp


class Auth(CuMarcaje):

    RUTE = (('get', '/api/marcaje/vault-pin'), ('put', '/api/marcaje/vault-pin'), ('patch', '/api/marcaje/vault-pin'),
            ('post', '/api/marcaje/vault-pin/lot'))

    def test_fara_token_401_pe_toate_rutele(self):
        for metoda, cale in self.RUTE:
            with self.subTest(metoda=metoda, cale=cale):
                self.assertEqual(getattr(self.client, metoda)(cale, json={}).status_code, 401)

    def test_token_gresit_401_si_nu_scrie_nimic(self):
        for metoda, cale in self.RUTE:
            with self.subTest(metoda=metoda, cale=cale):
                r = getattr(self.client, metoda)(cale, json={'cheie': C1, 'chei': [C1]}, headers={'Authorization': 'Bearer gresit'})
                self.assertEqual(r.status_code, 401)
        self.assertEqual(self.numar(), 0)

    def test_dispozitivul_nu_e_pe_lista_de_refuzuri(self):
        from utils import device_token_denied
        for metoda, cale in self.RUTE:
            self.assertFalse(device_token_denied(metoda.upper(), cale), (metoda, cale))

    def test_dispozitivul_si_masina_pot_amandoua(self):
        for token, cheie in ((DEVICE, C1), (FULL, C2)):
            self.ok(self.pune(cheie, token=token))
        self.assertEqual(sorted(self.chei()), sorted([C1, C2]))
        self.assertEqual(sorted(m['cheie'] for m in self.lista(token=FULL)['marcaje']), sorted([C1, C2]))

    def test_sesiunea_lui_ion_poate_citi(self):
        self.assertEqual(self.login().status_code, 200)
        self.pune(C1)
        r = self.client.get(self.url())
        self.assertEqual(r.status_code, 200)
        self.assertEqual([m['cheie'] for m in r.get_json()['marcaje']], [C1])


class Citire(CuMarcaje):

    def test_un_tip_fara_marcaje_da_lista_goala(self):
        self.assertEqual(self.lista(), {'tip': TIP, 'marcaje': []})
        self.assertEqual(self.lista('stire-later'), {'tip': 'stire-later', 'marcaje': []})

    def test_cele_mai_noi_intai(self):
        for cheie in (C2, C1, C3):
            self.ok(self.pune(cheie))
            self.acum += timedelta(seconds=5)
        self.assertEqual(self.chei(), [C3, C1, C2])

    def test_la_egalitate_ordinea_e_dupa_cheie(self):
        self.ok(self.lot([C3, C1, C2]))
        self.assertEqual(self.chei(), sorted([C1, C2, C3]))

    def test_forma_unui_marcaj(self):
        self.ok(self.pune(C1, date={'ordine': 2}))
        self.assertEqual(self.lista(), {'tip': TIP, 'marcaje': [{'cheie': C1, 'la': '2026-12-11T09:00:00.123Z', 'date': {'ordine': 2}}]})

    def test_fara_date_vine_null(self):
        self.ok(self.pune(C1))
        self.assertIsNone(self.lista()['marcaje'][0]['date'])

    def test_fiecare_tip_isi_are_marcajele_lui(self):
        self.ok(self.pune(C1))
        self.ok(self.pune(C1, tip='stire-later'))
        self.ok(self.pune(C2, tip='stire-later'))
        self.assertEqual(self.chei(), [C1])
        self.assertEqual(sorted(self.chei('stire-later')), sorted([C1, C2]))
        self.assertEqual(self.numar(), 3)

    def test_un_rand_cu_date_stricat_nu_darama_lista(self):
        self.sql("INSERT INTO marcaje (tip, cheie, la, date) VALUES (?, ?, 'z', '{nu e json')", TIP, C1)
        self.assertEqual(self.lista()['marcaje'], [{'cheie': C1, 'la': 'z', 'date': None}])

    def test_tip_gresit_400(self):
        for tip in ('Vault-Pin', 'vault_pin', 'vault.pin', 'a' * 41, 'vault%20pin', 'românia', '-'.join(['a'] * 30)):
            with self.subTest(tip=tip):
                self.eroare(self.client.get(self.url(tip), headers=self.h()), 400, 'tip_invalid')

    def test_tipul_de_40_de_caractere_e_bun(self):
        self.ok(self.pune(C1, tip='a' * 40))
        self.assertEqual(self.chei('a' * 40), [C1])
        self.eroare(self.pune(C1, tip='a' * 41), 400, 'tip_invalid')
        self.assertEqual(self.numar(), 1)


class Un_marcaj(CuMarcaje):

    def test_pune_marcaj(self):
        r = self.ok(self.pune(C1))
        self.assertEqual(r, {'tip': TIP, 'cheie': C1, 'activ': True, 'la': '2026-12-11T09:00:00.123Z'})
        self.assertEqual([tuple(x) for x in self.sql('SELECT tip, cheie, la, date FROM marcaje')], [(TIP, C1, '2026-12-11T09:00:00.123Z', None)])

    def test_activ_e_implicit_true(self):
        self.assertTrue(self.ok(self.pune(C1))['activ'])
        self.assertTrue(self.ok(self.pune(C2, activ=True))['activ'])

    def test_scoate_marcaj(self):
        self.pune(C1)
        self.pune(C2)
        r = self.ok(self.pune(C1, activ=False))
        self.assertEqual(r, {'tip': TIP, 'cheie': C1, 'activ': False, 'la': None})
        self.assertEqual(self.chei(), [C2])

    def test_patch_e_acelasi_lucru(self):
        self.ok(self.client.patch(self.url(), json={'cheie': C1}, headers=self.h()))
        self.assertEqual(self.chei(), [C1])

    def test_repetat_nu_schimba_nimic_nici_momentul(self):
        prima = self.ok(self.pune(C1))
        self.acum += timedelta(minutes=30)
        a_doua = self.ok(self.pune(C1))
        self.assertEqual(a_doua, prima, 'acelasi raspuns, cu momentul dintai')
        self.assertEqual(self.numar(), 1)
        self.ok(self.pune(C2))
        self.acum += timedelta(minutes=1)
        self.ok(self.pune(C1))
        self.assertEqual(self.chei(), [C2, C1], 'a pune din nou un marcaj deja pus nu-l urca in capul listei')

    def test_a_scoate_un_marcaj_care_nu_exista_e_tot_200(self):
        self.assertEqual(self.ok(self.pune(C1, activ=False))['activ'], False)
        self.ok(self.pune(C1, activ=False))
        self.assertEqual(self.chei(), [])

    def test_se_poate_pune_din_nou_dupa_ce_a_fost_scos(self):
        self.pune(C1)
        self.pune(C1, activ=False)
        self.acum += timedelta(hours=1)
        r = self.ok(self.pune(C1))
        self.assertEqual(r['la'], '2026-12-11T10:00:00.123Z', 'marcaj nou, moment nou')
        self.assertEqual(self.chei(), [C1])

    def test_date_trimise_din_nou_se_rescriu_lipsa_le_pastreaza_null_le_sterge(self):
        self.pune(C1, date={'ordine': 1})
        self.pune(C1, date={'ordine': 3.5, 'nota': 'x'})
        self.assertEqual(self.lista()['marcaje'][0]['date'], {'ordine': 3.5, 'nota': 'x'})
        self.pune(C1)
        self.assertEqual(self.lista()['marcaje'][0]['date'], {'ordine': 3.5, 'nota': 'x'}, 'fara `date` in cerere, valoarea ramane')
        self.pune(C1, date=None)
        self.assertIsNone(self.lista()['marcaje'][0]['date'])

    def test_date_pe_un_marcaj_existent_nu_schimba_momentul(self):
        self.pune(C1)
        self.acum += timedelta(minutes=5)
        r = self.ok(self.pune(C1, date={'ordine': 2}))
        self.assertEqual(r['la'], '2026-12-11T09:00:00.123Z')

    def test_date_cu_activ_false_se_ignora(self):
        self.pune(C1)
        self.ok(self.pune(C1, activ=False, date={'ordine': 9}))
        self.assertEqual(self.chei(), [])

    def test_cheia_cu_slash_punct_majuscule_si_diacritice_ajunge_intreaga(self):
        for cheie in (C1, C2, C3, 'wiki/job/Ținte și MLFB.v2.md', 'a', 'x' * 300):
            with self.subTest(cheie=cheie[:40]):
                self.ok(self.pune(cheie))
        self.assertIn(C3, self.chei())
        self.assertIn('x' * 300, self.chei())
        self.assertEqual(self.numar(), 6)

    def test_cheia_nu_se_normalizeaza_nici_nu_se_taie(self):
        cu_spatii = ' wiki/job/a b.md '
        self.ok(self.pune(cu_spatii))
        self.assertEqual(self.chei(), [cu_spatii])

    def test_cheie_gresita_400_si_nu_scrie(self):
        gresite = {'lipsa': None, 'goala': '', 'peste 300': 'a' * 301, 'numar': 5, 'lista': [C1], 'null': None, 'obiect': {'a': 1}, 'bool': True,
                   'rand nou': 'a\nb', 'tab': 'a\tb', 'nul': 'a\x00b', 'del': 'a\x7fb', 'control C1': 'a\x85b', 'surogat': 'a\ud800b'}
        for eticheta, cheie in gresite.items():
            with self.subTest(eticheta):
                corp = {} if eticheta == 'lipsa' else {'cheie': cheie}
                r = self.client.put(self.url(), data=json.dumps(corp), content_type='application/json', headers=self.h())
                self.eroare(r, 400, 'cheie_invalid')
        self.assertEqual(self.numar(), 0)

    def test_date_gresit_400_si_nu_scrie(self):
        gresite = {'text': 'x', 'numar': 5, 'lista': [1], 'bool': False, 'ordine text': {'ordine': '1'}, 'ordine bool': {'ordine': True},
                   'ordine null': {'ordine': None}, 'ordine lista': {'ordine': [1]}, 'peste 2 KB': {'nota': 'a' * 2100},
                   'peste 2 KB in octeti': {'nota': 'ș' * 1100}}
        for eticheta, date in gresite.items():
            with self.subTest(eticheta):
                self.eroare(self.pune(C1, date=date), 400, 'date_invalid')
        self.assertEqual(self.numar(), 0)

    def test_date_cu_nan_400(self):
        r = self.client.put(self.url(), data='{"cheie": "a", "date": {"ordine": NaN}}', content_type='application/json', headers=self.h())
        self.eroare(r, 400, 'date_invalid')
        r = self.client.put(self.url(), data='{"cheie": "a", "date": {"altceva": Infinity}}', content_type='application/json', headers=self.h())
        self.eroare(r, 400, 'date_invalid')
        self.assertEqual(self.numar(), 0)

    def test_date_la_limita_e_bun(self):
        # 2048 de octeti serializati compact: {"n":"<2038 de a>"} = 8 + 2038 + 2 = 2048
        gol = len(json.dumps({'n': ''}, separators=(',', ':')))
        self.ok(self.pune(C1, date={'n': 'a' * (2048 - gol)}))
        self.eroare(self.pune(C2, date={'n': 'a' * (2049 - gol)}), 400, 'date_invalid')
        self.assertEqual(self.chei(), [C1])

    def test_corp_gresit_400(self):
        for corp in ({'cheie': C1, 'altceva': 1}, {'cheie': C1, 'activ': 'da'}, {'cheie': C1, 'activ': 1}, {'cheie': C1, 'activ': None},
                     {'chei': [C1]}, [], 'x', 5):
            with self.subTest(corp=corp):
                self.eroare(self.client.put(self.url(), json=corp, headers=self.h()), 400, 'corp_invalid')
        for corp in ('nu e json', ''):
            with self.subTest(corp=corp):
                self.eroare(self.client.put(self.url(), data=corp, headers=self.h()), 400, 'corp_invalid')
        self.eroare(self.client.put(self.url(), data='{"cheie": "a"}', content_type='text/plain', headers=self.h()), 400, 'corp_invalid')
        self.assertEqual(self.numar(), 0)

    def test_corpul_gresit_nu_scrie_nici_cand_tipul_e_bun_si_cheia_buna(self):
        self.eroare(self.pune(C1, activ='nu'), 400, 'corp_invalid')
        self.assertEqual(self.numar(), 0)

    def test_tip_gresit_400_pe_scriere(self):
        self.eroare(self.pune(C1, tip='Vault'), 400, 'tip_invalid')
        self.eroare(self.lot([C1], tip='Vault'), 400, 'tip_invalid')
        self.assertEqual(self.numar(), 0)

    def test_tipul_gresit_se_spune_inaintea_corpului(self):
        r = self.client.put(self.url('Vault'), data='nu e json', headers=self.h())
        self.eroare(r, 400, 'tip_invalid')


class Un_lot(CuMarcaje):

    def test_marcheaza_mai_multe_deodata(self):
        r = self.ok(self.lot([C1, C2, C3]))
        self.assertEqual(r, {'tip': TIP, 'marcate': 3})
        self.assertEqual(sorted(self.chei()), sorted([C1, C2, C3]))

    def test_repetat_da_marcate_0(self):
        self.lot([C1, C2])
        self.assertEqual(self.ok(self.lot([C1, C2]))['marcate'], 0)
        self.assertEqual(self.ok(self.lot([C1, C3]))['marcate'], 1, 'doar C3 e nou')
        self.assertEqual(self.numar(), 3)

    def test_cheile_care_se_repeta_in_lista_se_numara_o_data(self):
        self.assertEqual(self.ok(self.lot([C1, C1, C2, C1]))['marcate'], 2)

    def test_scoate_un_lot(self):
        self.lot([C1, C2, C3])
        self.assertEqual(self.ok(self.lot([C1, C3, 'nu/a-fost-marcata'], activ=False))['marcate'], 2)
        self.assertEqual(self.chei(), [C2])
        self.assertEqual(self.ok(self.lot([C1, C3], activ=False))['marcate'], 0)

    def test_un_lot_nu_atinge_alt_tip(self):
        self.ok(self.pune(C1, tip='stire-later'))
        self.lot([C1, C2])
        self.ok(self.lot([C1, C2], activ=False))
        self.assertEqual(self.chei('stire-later'), [C1])

    def test_plafonul_de_100_de_chei(self):
        chei = ['wiki/job/nota-%03d.md' % n for n in range(100)]
        self.assertEqual(self.ok(self.lot(chei))['marcate'], 100)
        self.eroare(self.lot(chei + ['wiki/job/nota-100.md']), 400, 'corp_invalid')
        self.assertEqual(self.numar(), 100, 'lotul peste plafon nu scrie nimic')

    def test_lista_goala_sau_ne_lista_400(self):
        for chei in ([], None, C1, {'a': 1}, 7):
            with self.subTest(chei=chei):
                self.eroare(self.lot(chei), 400, 'corp_invalid')
        self.eroare(self.client.post(self.url(TIP, '/lot'), json={}, headers=self.h()), 400, 'corp_invalid')

    def test_o_cheie_gresita_anuleaza_tot_lotul(self):
        for chei in ([C1, ''], [C1, 5], [C1, None], [C1, 'a' * 301], [C1, 'a\nb'], [C1, ['x']]):
            with self.subTest(chei=chei):
                self.eroare(self.lot(chei), 400, 'cheie_invalid')
        self.assertEqual(self.numar(), 0)

    def test_corp_gresit_400(self):
        for corp in ({'chei': [C1], 'altceva': 1}, {'chei': [C1], 'activ': 'nu'}, {'chei': [C1], 'date': {'ordine': 1}}, {'cheie': C1}, [], 'x'):
            with self.subTest(corp=corp):
                r = self.client.post(self.url(TIP, '/lot'), json=corp, headers=self.h())
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn('code', r.get_json())
        self.assertEqual(self.numar(), 0)

    def test_un_lot_are_acelasi_moment_pentru_toate(self):
        self.lot([C1, C2])
        self.assertEqual(self.sql('SELECT COUNT(DISTINCT la) FROM marcaje')[0][0], 1)


class Esecuri(CuMarcaje):

    def test_baza_ocupata_da_503_cu_cod(self):
        with mock.patch.object(marcaje, 'get_db', side_effect=sqlite3.OperationalError('database is locked')):
            for r in (self.client.get(self.url(), headers=self.h()), self.pune(C1), self.lot([C1])):
                self.eroare(r, 503, 'baza_ocupata')

    def test_alta_eroare_de_baza_nu_se_ascunde_ca_503(self):
        with mock.patch.object(marcaje, 'get_db', side_effect=sqlite3.OperationalError('no such table: marcaje')):
            try:
                r = self.client.get(self.url(), headers=self.h())
            except sqlite3.OperationalError:
                return                                      # aplicatia in modul de test lasa eroarea sa treaca
            self.assertEqual(r.status_code, 500)

    def test_un_lot_care_pica_la_mijloc_nu_lasa_nimic_scris(self):
        c = sqlite3.connect(self.db)
        try:
            c.execute("CREATE TRIGGER trg_test_marcaje_boom BEFORE INSERT ON marcaje WHEN NEW.cheie = 'boom' BEGIN SELECT RAISE(ABORT, 'boom'); END")
            c.commit()
        finally:
            c.close()
        self.addCleanup(self.sql, 'DROP TRIGGER IF EXISTS trg_test_marcaje_boom')
        try:
            r = self.lot([C1, C2, 'boom', C3])
            self.assertEqual(r.status_code, 500)
        except sqlite3.IntegrityError:
            pass
        self.assertEqual(self.numar(), 0, 'lotul e totul sau nimic')
        self.ok(self.pune(C1))                              # conexiunea s-a inchis curat: baza nu ramane blocata

    def test_cererea_esuata_lasa_un_rand_in_log_fara_corp_si_fara_token(self):
        with self.assertLogs('pif_dashboard', level='WARNING') as log:
            self.client.put(self.url(), json={'cheie': 'secret-in-corp\n', 'activ': 'x'}, headers=self.h())
            self.client.put(self.url('Gresit'), json={'cheie': C1}, headers=self.h())
        text = '\n'.join(log.output)
        self.assertIn('PUT /api/marcaje/vault-pin -> 400 cheie_invalid', text)
        self.assertIn('PUT /api/marcaje/Gresit -> 400 tip_invalid', text)
        self.assertNotIn('secret-in-corp', text)
        self.assertNotIn(DEVICE, text)


if __name__ == '__main__':
    unittest.main()
