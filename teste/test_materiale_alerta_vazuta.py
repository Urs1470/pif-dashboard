"""Alertele luate in seama: `PUT /api/materiale/alerta` si cum le arata `GET /api/materiale`.

Ion bifeaza in Torqa o alerta ca vazuta, ca sa iasa din lista. Ce se pazeste, tacut daca se strica:
  - alerta bifata primeste `vazuta: {la}` la citire, `false` o aduce inapoi, a doua bifa pastreaza ora;
  - corpul gresit da 400 cu numele campului, o alerta care nu e in colectare da 409, niciuna nu scrie;
  - marcajul traieste in `app_settings`, deci o colectare noua cu aceeasi alerta il pastreaza;
  - o alerta de livrare care spune altceva (alt material, alt termen) reapare, iar marcajul pleaca la colectare;
  - o alerta disparuta din colectare isi pierde marcajul: daca revine, e alerta noua;
  - tokenul de dispozitiv (Torqa) scrie.
"""

import json

from _aplicatia import DEVICE, FULL
from test_materiale_bifa import PID, PID2, Baza, proiect

CT = {'tip': 'ct_fara_lm', 'din': '2026-11-10', 'ref': 'CT26004078',
      'text': 'CT26004078 nu e alocat pe niciun LM în BC (creat 10.11.2026)'}
REF_START = 'perioada|7|2026-12-01'


def livrare(lista='Articol A (05.12 confirmat)', n=1):
    return {'tip': 'livrare_dupa_start', 'din': '2026-12-01', 'ref': REF_START, 'n': n,
            'text': 'Perioada planificată începe pe 01.12, iar %d materiale vin după start: %s' % (n, lista)}


class Vazute(Baza):

    def setUp(self):
        super().setUp()
        self.sql("DELETE FROM app_settings WHERE key = 'materiale_alerte_vazute'")

    def ia_in_seama(self, alerta, vazuta=True, pid=PID, token=FULL):
        return self.client.put('/api/materiale/alerta', headers=self.bearer(token) if token else {},
                               json={'proiect_id': pid, 'tip': alerta['tip'], 'ref': alerta['ref'], 'vazuta': vazuta})

    def alerta_in(self, tip, pid=PID):
        return next(a for a in self.proiect_in(self.citeste(), pid)['alerte'] if a['tip'] == tip)

    def stocate(self):
        r = self.sql("SELECT value FROM app_settings WHERE key = 'materiale_alerte_vazute'")
        return json.loads(r[0][0]) if r else None

    def test_alerta_bifata_apare_vazuta_iar_false_o_aduce_inapoi(self):
        self.snapshot(proiect(alerte=[CT, livrare()]))
        r = self.ia_in_seama(CT)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json(), {'ok': True, 'vazuta': {'la': '2026-11-25T10:00:00Z'}})
        self.assertEqual(self.alerta_in('ct_fara_lm')['vazuta'], {'la': '2026-11-25T10:00:00Z'})
        self.assertNotIn('vazuta', self.alerta_in('livrare_dupa_start'))
        self.assertEqual(self.ia_in_seama(CT, False).get_json(), {'ok': True, 'vazuta': None})
        self.assertNotIn('vazuta', self.alerta_in('ct_fara_lm'))
        self.assertEqual(self.ia_in_seama(CT, False).status_code, 200)
        self.assertEqual(self.stocate(), {})

    def test_a_doua_bifa_pastreaza_ora(self):
        self.snapshot(proiect(alerte=[CT]))
        self.ia_in_seama(CT)
        self.acum = self.acum.replace(hour=15)
        self.assertEqual(self.ia_in_seama(CT).get_json()['vazuta'], {'la': '2026-11-25T10:00:00Z'})

    def test_corp_gresit_da_400_si_alerta_necunoscuta_409_fara_sa_scrie(self):
        self.snapshot(proiect(alerte=[CT]))
        for corp, camp in (({'proiect_id': '', 'tip': 'x', 'ref': 'y', 'vazuta': True}, 'proiect_id'),
                           ({'proiect_id': PID, 'tip': '', 'ref': 'y', 'vazuta': True}, 'tip'),
                           ({'proiect_id': PID, 'tip': 'x', 'ref': None, 'vazuta': True}, 'ref'),
                           ({'proiect_id': PID, 'tip': 'x', 'ref': 'y', 'vazuta': 'da'}, 'vazuta'),
                           ({'proiect_id': PID, 'tip': 'x', 'ref': 'y'}, 'vazuta')):
            r = self.client.put('/api/materiale/alerta', json=corp, headers=self.bearer(FULL))
            self.assertEqual(r.status_code, 400, corp)
            self.assertIn(camp, r.get_json()['error'])
        self.assertEqual(self.ia_in_seama({'tip': 'ct_fara_lm', 'ref': 'CT-altul'}).status_code, 409)
        self.assertEqual(self.ia_in_seama(CT, pid=PID2).status_code, 409)
        self.assertIsNone(self.stocate())

    def test_fara_snapshot_da_409(self):
        self.assertEqual(self.ia_in_seama(CT).status_code, 409)

    def test_fara_token_401_iar_dispozitivul_scrie(self):
        self.snapshot(proiect(alerte=[CT]))
        self.assertEqual(self.ia_in_seama(CT, token=None).status_code, 401)
        self.assertEqual(self.ia_in_seama(CT, token=DEVICE).status_code, 200)
        self.assertIn('vazuta', self.alerta_in('ct_fara_lm'))

    def test_marcajul_ramane_dupa_o_colectare_cu_aceeasi_alerta(self):
        self.snapshot(proiect(alerte=[CT, livrare()]))
        self.ia_in_seama(CT)
        self.ia_in_seama(livrare())
        zile = dict(CT, text='CT26004078 nu e alocat pe niciun LM în BC (creat 10.11.2026), alt text')
        self.snapshot(proiect(alerte=[zile, livrare()]), generat='2026-11-26T08:00:00+02:00')
        self.assertIn('vazuta', self.alerta_in('ct_fara_lm'))
        self.assertIn('vazuta', self.alerta_in('livrare_dupa_start'))

    def test_alerta_de_livrare_schimbata_reapare_si_marcajul_pleaca(self):
        self.snapshot(proiect(alerte=[livrare()]))
        self.ia_in_seama(livrare())
        alta = livrare('Articol A (05.12 confirmat); Articol B (09.12 planificat)', 2)
        self.snapshot(proiect(alerte=[alta]), generat='2026-11-26T08:00:00+02:00')
        self.assertNotIn('vazuta', self.alerta_in('livrare_dupa_start'))
        self.assertEqual(self.stocate(), {})

    def test_alerta_disparuta_isi_pierde_marcajul_si_revine_ca_noua(self):
        self.snapshot(proiect(alerte=[CT]), proiect(PID2, alerte=[CT]))
        self.ia_in_seama(CT)
        self.ia_in_seama(CT, pid=PID2)
        self.snapshot(proiect(alerte=[]), generat='2026-11-26T08:00:00+02:00')
        self.assertIsNone(self.stocate().get(PID))
        self.assertEqual(self.stocate(), {})
        self.snapshot(proiect(alerte=[CT]), generat='2026-11-27T08:00:00+02:00')
        self.assertNotIn('vazuta', self.alerta_in('ct_fara_lm'))

    def test_valoare_stricata_in_app_settings_nu_strica_citirea_nici_o_bifa_noua(self):
        self.snapshot(proiect(alerte=[CT]))
        self.sql("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('materiale_alerte_vazute', 'nu-e-json')")
        self.assertNotIn('vazuta', self.alerta_in('ct_fara_lm'))
        self.assertEqual(self.ia_in_seama(CT).status_code, 200)
        self.assertIn('vazuta', self.alerta_in('ct_fara_lm'))
