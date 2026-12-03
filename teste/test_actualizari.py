"""Butonul „Update now”: `/api/actualizari` (cererea din Torqa, preluarea si raportul PC-ului de job).

Ce se pazeste, tacut daca se strica:
  - Torqa (tokenul de dispozitiv) deschide o cerere si o citeste; a doua apasare nu dubleaza nimic;
  - doar masina preia si raporteaza (dispozitivul primeste 403), iar o cerere se preia o singura data;
  - rezultatul ajunge in `ultima`, cu ora si mesajul, iar cererea se inchide;
  - o cerere nepreluata in 10 minute si una neterminata in 40 devin `fail`, cu motivul;
  - un raport intarziat pe o cerere expirata castiga;
  - fisierul se scrie atomic, intr-un director temporar (niciodata `uploads/` din proiect).
"""

import json
import os
from datetime import timedelta

from _aplicatia import DEVICE, FULL, CuAplicatia
from blueprints import actualizari


class TestActualizari(CuAplicatia):

    def setUp(self):
        super().setUp()
        self.dir = self.dir_temp()
        self.patch(actualizari, 'DIR_ACTUALIZARI', self.dir)

    def cere(self, sursa='materiale', token=DEVICE):
        return self.client.post('/api/actualizari/%s' % sursa, headers=self.bearer(token))

    def stare(self, token=DEVICE):
        r = self.client.get('/api/actualizari', headers=self.bearer(token))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def preia(self, uid, token=FULL):
        return self.client.post('/api/actualizari/%s/preluat' % uid, headers=self.bearer(token))

    def gata(self, uid, corp, token=FULL):
        return self.client.post('/api/actualizari/%s/gata' % uid, headers=self.bearer(token), json=corp)

    def muta_ceasul(self, minute):
        acum = actualizari._acum() + timedelta(minutes=minute)
        self.patch(actualizari, '_acum', lambda: acum)

    def test_fara_nimic_cele_doua_surse_sunt_goale(self):
        st = self.stare()
        self.assertEqual(set(st['surse']), {'materiale', 'mail'})
        for s in st['surse'].values():
            self.assertEqual(s, {'cerere': None, 'ultima': None})
        self.assertTrue(st['acum'].endswith('Z'))

    def test_dispozitivul_deschide_cererea_a_doua_apasare_e_aceeasi(self):
        r1 = self.cere()
        self.assertEqual(r1.status_code, 201, r1.get_data(as_text=True))
        c = r1.get_json()['cerere']
        self.assertEqual((c['stare'], c['sursa'], c['job'], c['preluat']), ('asteapta', 'materiale', 'materiale', None))
        r2 = self.cere()
        self.assertEqual(r2.status_code, 200)
        self.assertFalse(r2.get_json()['nou'])
        self.assertEqual(r2.get_json()['cerere']['uid'], c['uid'])
        self.assertEqual(self.stare()['surse']['materiale']['cerere']['uid'], c['uid'])
        self.assertIsNone(self.stare()['surse']['mail']['cerere'])

    def test_mail_porneste_jobul_mail_tasks(self):
        self.assertEqual(self.cere('mail').get_json()['cerere']['job'], 'mail-tasks')

    def test_sursa_necunoscuta_da_404(self):
        self.assertEqual(self.cere('calendar').status_code, 404)

    def test_fara_autentificare_401(self):
        self.assertEqual(self.client.get('/api/actualizari').status_code, 401)
        self.assertEqual(self.client.post('/api/actualizari/materiale').status_code, 401)

    def test_fluxul_complet_ok(self):
        uid = self.cere().get_json()['cerere']['uid']
        r = self.preia(uid)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(self.stare()['surse']['materiale']['cerere']['stare'], 'ruleaza')
        self.assertEqual(self.preia(uid).status_code, 409)          # a doua preluare nu porneste a doua rulare
        r = self.gata(uid, {'rezultat': 'ok', 'mesaj': 'Colectat acum.'})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        s = self.stare()['surse']['materiale']
        self.assertIsNone(s['cerere'])
        self.assertEqual((s['ultima']['uid'], s['ultima']['rezultat'], s['ultima']['mesaj']), (uid, 'ok', 'Colectat acum.'))
        self.assertTrue(s['ultima']['terminat'].endswith('Z'))
        self.assertEqual(self.cere().status_code, 201)               # dupa final, o cerere noua se poate deschide

    def test_rularea_picata_ajunge_cu_motivul(self):
        uid = self.cere('mail').get_json()['cerere']['uid']
        self.preia(uid)
        self.gata(uid, {'rezultat': 'fail', 'mesaj': 'getaddrinfo failed'})
        u = self.stare()['surse']['mail']['ultima']
        self.assertEqual((u['rezultat'], u['mesaj']), ('fail', 'getaddrinfo failed'))

    def test_dispozitivul_nu_preia_si_nu_raporteaza(self):
        uid = self.cere().get_json()['cerere']['uid']
        self.assertEqual(self.preia(uid, token=DEVICE).status_code, 403)
        self.assertEqual(self.gata(uid, {'rezultat': 'ok'}, token=DEVICE).status_code, 403)
        self.assertEqual(self.stare()['surse']['materiale']['cerere']['stare'], 'asteapta')

    def test_corp_gresit_la_gata_da_400(self):
        uid = self.cere().get_json()['cerere']['uid']
        self.assertEqual(self.gata(uid, {'rezultat': 'poate'}).status_code, 400)
        self.assertEqual(self.gata(uid, {'rezultat': 'ok', 'mesaj': 3}).status_code, 400)
        self.assertEqual(self.client.post('/api/actualizari/%s/gata' % uid, headers=self.bearer(),
                                          data='nu e json').status_code, 400)

    def test_uid_necunoscut_sau_invalid(self):
        self.assertEqual(self.preia('0123456789ab').status_code, 404)
        self.assertEqual(self.preia('../x').status_code, 404)        # nu se potriveste cu ruta deloc
        self.assertEqual(self.preia('NU-E-HEX-AICI').status_code, 400)

    def test_nepreluata_in_10_minute_devine_fail(self):
        self.cere()
        self.muta_ceasul(11)
        s = self.stare()['surse']['materiale']
        self.assertIsNone(s['cerere'])
        self.assertEqual(s['ultima']['rezultat'], 'fail')
        self.assertIn('n-a preluat', s['ultima']['mesaj'])

    def test_neterminata_in_40_de_minute_devine_fail_iar_raportul_intarziat_castiga(self):
        uid = self.cere().get_json()['cerere']['uid']
        self.preia(uid)
        self.muta_ceasul(41)
        s = self.stare()['surse']['materiale']
        self.assertEqual(s['ultima']['rezultat'], 'fail')
        self.assertIn('n-a raportat', s['ultima']['mesaj'])
        self.assertEqual(self.gata(uid, {'rezultat': 'ok', 'mesaj': 'Colectat acum.'}).status_code, 200)
        self.assertEqual(self.stare()['surse']['materiale']['ultima']['rezultat'], 'ok')

    def test_fisierul_e_scris_atomic_si_fara_resturi(self):
        self.cere()
        fisiere = sorted(os.listdir(self.dir))
        self.assertEqual(fisiere, ['stare.json', 'stare.lock'])
        with open(os.path.join(self.dir, 'stare.json'), encoding='utf-8') as fh:
            self.assertEqual(json.load(fh)['materiale']['cerere']['stare'], 'asteapta')

    def test_fisier_corupt_nu_strica_citirea(self):
        with open(os.path.join(self.dir, 'stare.json'), 'w', encoding='utf-8') as fh:
            fh.write('{taiat')
        self.assertEqual(self.stare()['surse']['materiale'], {'cerere': None, 'ultima': None})
        self.assertEqual(self.cere().status_code, 201)
