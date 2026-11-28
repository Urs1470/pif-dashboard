"""Erorile Torqa: `POST /api/torqa/erori`, `GET /api/torqa/erori`, `POST /api/torqa/erori/<fp>/stare`.

Ce se pazeste, tacut daca se strica:
  - un raport valid creeaza o intrare (`nou: true`), iar al doilea cu aceeasi amprenta o numara
    (`nou: false`, `nr` creste, `ultima` se muta, versiunile si platformele se aduna, cel mult 10 versiuni);
  - contractul e strict: camp in plus, tip gresit, mesaj peste 300 de caractere, caractere de control,
    amprenta care nu e hex de 16, platforma necunoscuta = 400 cu calea campului si fisierul NEATINS;
    corp peste 4096 de octeti = 413;
  - autentificarea: fara token 401; sesiunea cere CSRF; tokenul de dispozitiv poate doar RAPORTA (POST), nu citeste
    lista si nu schimba starea (401 ca la celelalte rute interzise lui); tokenul de masina face tot;
  - plafonul de 500 de amprente: la plin, o amprenta noua scoate cea mai veche `inchis`; fara `inchis`, 429;
  - starile: `nou` -> `in_reparat` (cere `job`, pune `job_la`) -> `inchis` (pastreaza jobul, pune `inchis_la`);
    aceeasi stare de doua ori = `schimbat: false` si nimic scris; `nou` sterge jobul; amprenta necunoscuta 404;
  - doi workeri care raporteaza aceeasi amprenta deodata nu pierd nicio numarare;
  - limite pe token (sesiune / masina / dispozitiv): 30 de raportari pe ora si 10 amprente noi pe zi; peste = 429 si NICIO scriere;
    un alt token are numaratoarea lui, iar fereastra expira;
  - o amprenta `inchis` care reapare intr-o versiune nevazuta pana atunci revine `nou` (istoricul ramane: `inchideri`,
    `redeschideri`, `redeschisa_la`, jobul si `job_la`); in aceeasi versiune sau cand nu e `inchis`, nu;
  - un fisier stricat nu da 500: se trateaza ca gol.
Directorul datelor e unul temporar: un test nu scrie niciodata in `uploads/` din proiect.
"""

import json
import os
import threading
from unittest import mock
from datetime import datetime, timedelta, timezone

from _aplicatia import DEVICE, FULL, CuAplicatia
import ratelimit
from blueprints import torqa_erori
from utils import device_token_denied

T0 = datetime(2026, 11, 28, 9, 0, 0, tzinfo=timezone.utc)
FP = 'a1b2c3d4e5f60718'
FP2 = '0011223344556677'


def raport(**camp):
    base = {'v': 1, 'fp': FP, 'mesaj': "Cannot read properties of undefined (reading 'x')",
            'frame': 'TaskService.update', 'versiune': '19.1.0+torqa.1173', 'ruta': '/tag/:id/tasks',
            'platforma': 'android'}
    base.update(camp)
    return {k: v for k, v in base.items() if v is not None}


class TorqaErori(CuAplicatia):

    def setUp(self):
        super().setUp()
        self.dir = os.path.join(self.dir_temp(), 'torqa-erori')
        self.patch(torqa_erori, 'DIR_ERORI', self.dir)
        self.ceas = [T0]
        self.patch(torqa_erori, '_acum', lambda: self.ceas[0])
        # limitele pe token au testele lor; celelalte teste raporteaza mult mai mult de 30 pe ora
        for l in (torqa_erori.limita_raport, torqa_erori.limita_noi):
            l.goleste()
            self.addCleanup(l.goleste)
        self.patch(torqa_erori.limita_raport, 'limita', 10_000)
        self.patch(torqa_erori.limita_noi, 'limita', 10_000)

    def trece(self, **kw):
        self.ceas[0] = self.ceas[0] + timedelta(**kw)

    def trimite(self, corp=None, token=FULL, **camp):
        return self.client.post('/api/torqa/erori', json=raport(**camp) if corp is None else corp,
                                headers=self.bearer(token) if token else {})

    def trimite_ok(self, **camp):
        r = self.trimite(**camp)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def lista(self, token=FULL, **q):
        return self.client.get('/api/torqa/erori', headers=self.bearer(token) if token else {}, query_string=q)

    def lista_ok(self, **q):
        r = self.lista(**q)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def stare(self, fp, corp, token=FULL):
        return self.client.post('/api/torqa/erori/%s/stare' % fp, json=corp, headers=self.bearer(token) if token else {})

    def brut(self):
        try:
            with open(os.path.join(self.dir, 'erori.json'), 'rb') as fh:
                return fh.read()
        except FileNotFoundError:
            return None

    # ----------------------------------------------------------------------- raportul

    def test_primul_raport_face_intrarea_si_al_doilea_o_numara(self):
        self.assertEqual(self.trimite_ok(), {'ok': True, 'nou': True, 'nr': 1, 'redeschisa': False})
        self.trece(minutes=5)
        self.assertEqual(self.trimite_ok(versiune='19.1.0+torqa.1174', platforma='web'), {'ok': True, 'nou': False, 'nr': 2, 'redeschisa': False})
        (e,) = self.lista_ok()['erori']
        self.assertEqual(e, {
            'fp': FP, 'mesaj': "Cannot read properties of undefined (reading 'x')", 'frame': 'TaskService.update',
            'ruta': '/tag/:id/tasks', 'platforme': ['android', 'web'], 'versiuni': ['19.1.0+torqa.1173', '19.1.0+torqa.1174'],
            'nr': 2, 'prima': '2026-11-28T09:00:00Z', 'ultima': '2026-11-28T09:05:00Z', 'stare': 'nou', 'job': None,
            'job_la': None, 'inchis_la': None, 'redeschisa_la': None, 'inchideri': 0, 'redeschideri': 0})

    def test_versiunile_raman_zece_cele_mai_noi_iar_una_revazuta_trece_la_coada(self):
        for i in range(12):
            self.trimite_ok(versiune='1.0.%d' % i)
        self.assertEqual(self.lista_ok()['erori'][0]['versiuni'], ['1.0.%d' % i for i in range(2, 12)])
        self.trimite_ok(versiune='1.0.5')
        self.assertEqual(self.lista_ok()['erori'][0]['versiuni'],
                         ['1.0.%d' % i for i in (2, 3, 4, 6, 7, 8, 9, 10, 11, 5)])

    def test_frame_e_optional_si_mesajul_se_taie_la_margini(self):
        self.trimite_ok(frame=None, mesaj='  Eroare  ')
        (e,) = self.lista_ok()['erori']
        self.assertEqual((e['frame'], e['mesaj']), ('', 'Eroare'))

    def test_a_doua_amprenta_e_alta_intrare_in_ordinea_primei_aparitii(self):
        self.trimite_ok(fp=FP2)
        self.trece(minutes=1)
        self.trimite_ok(fp=FP)
        j = self.lista_ok()
        self.assertEqual([e['fp'] for e in j['erori']], [FP2, FP])
        self.assertEqual((j['total'], j['numarate']), (2, {'nou': 2, 'in_reparat': 0, 'inchis': 0}))

    # ----------------------------------------------------------------------- validarea

    def test_corpurile_care_ies_din_contract_dau_400_cu_calea_si_nu_ating_fisierul(self):
        self.trimite_ok()
        inainte = self.brut()
        rele = [
            ('camp in plus', raport(titlu='Sun la Ana'), 'corp.titlu: camp necunoscut'),
            ('v lipsa', raport(v=None), 'v: trebuie sa fie 1'),
            ('v 2', raport(v=2), 'v: trebuie sa fie 1'),
            ('v true', raport(v=True), 'v: trebuie sa fie 1'),
            ('fp lipsa', raport(fp=None), 'fp: lipseste'),
            ('fp majuscule', raport(fp='A1B2C3D4E5F60718'), 'fp: 16 caractere'),
            ('fp scurt', raport(fp='abc'), 'fp: 16 caractere'),
            ('fp numar', raport(fp=1234567890123456), 'fp: trebuie sa fie text'),
            ('mesaj lipsa', raport(mesaj=None), 'mesaj: lipseste'),
            ('mesaj gol', raport(mesaj='   '), 'mesaj: nu poate fi gol'),
            ('mesaj 301', raport(mesaj='x' * 301), 'mesaj: maximum 300'),
            ('mesaj cu newline', raport(mesaj='a\nb'), 'mesaj: fara caractere de control'),
            ('frame 201', raport(frame='f' * 201), 'frame: maximum 200'),
            ('frame numar', raport(frame=5), 'frame: trebuie sa fie text'),
            ('versiune cu spatiu', raport(versiune='19 1'), 'versiune: litere'),
            ('versiune lunga', raport(versiune='1' * 41), 'versiune: maximum 40'),
            ('ruta 121', raport(ruta='/' + 'r' * 120), 'ruta: maximum 120'),
            ('ruta lipsa', raport(ruta=None), 'ruta: lipseste'),
            ('platforma necunoscuta', raport(platforma='tv'), 'platforma: una din'),
            ('platforma lipsa', raport(platforma=None), 'platforma: una din'),
            ('lista in loc de obiect', [raport()], 'corp: trebuie sa fie obiect'),
        ]
        for nume, corp, mesaj in rele:
            with self.subTest(nume):
                r = self.trimite(corp=corp)
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn(mesaj, r.get_json()['error'])
        self.assertEqual(self.brut(), inainte)

    def test_mesajul_de_300_de_caractere_trece_si_unul_de_301_nu(self):
        self.assertEqual(self.trimite(mesaj='m' * 300).status_code, 200)
        self.assertEqual(self.trimite(fp=FP2, mesaj='m' * 301).status_code, 400)

    def test_corp_care_nu_e_json_da_400_si_unul_mare_da_413(self):
        r = self.client.post('/api/torqa/erori', data='nu e json {', content_type='application/json', headers=self.bearer())
        self.assertEqual(r.status_code, 400)
        r = self.client.post('/api/torqa/erori', data=b'\xff\xfe', content_type='application/json', headers=self.bearer())
        self.assertEqual(r.status_code, 400)
        mare = json.dumps(raport(mesaj='m' * 300, frame='f' * 200)) + ' ' * 5000
        r = self.client.post('/api/torqa/erori', data=mare, content_type='application/json', headers=self.bearer())
        self.assertEqual(r.status_code, 413)
        self.assertIsNone(self.brut())

    # ----------------------------------------------------------------------- autentificarea

    def test_fara_token_401_si_nimic_scris(self):
        self.assertEqual(self.trimite(token=None).status_code, 401)
        self.assertEqual(self.trimite(token='gresit').status_code, 401)
        self.assertEqual(self.lista(token=None).status_code, 401)
        self.assertEqual(self.stare(FP, {'stare': 'inchis'}, token=None).status_code, 401)
        self.assertIsNone(self.brut())

    def test_tokenul_de_dispozitiv_doar_raporteaza(self):
        self.assertEqual(self.trimite(token=DEVICE).status_code, 200)
        self.assertEqual(self.lista(token=DEVICE).status_code, 401)
        self.assertEqual(self.lista(token=DEVICE, stare='nou').status_code, 401)
        self.assertEqual(self.stare(FP, {'stare': 'in_reparat', 'job': 'x'}, token=DEVICE).status_code, 401)
        self.assertEqual(self.lista_ok()['erori'][0]['stare'], 'nou')
        self.assertFalse(device_token_denied('POST', '/api/torqa/erori'))
        self.assertTrue(device_token_denied('GET', '/api/torqa/erori'))
        self.assertTrue(device_token_denied('POST', '/api/torqa/erori/%s/stare' % FP))

    def test_sesiunea_cu_csrf_raporteaza_si_citeste_iar_fara_csrf_nu(self):
        self.assertEqual(self.login().status_code, 200)
        self.assertEqual(self.client.post('/api/torqa/erori', json=raport()).status_code, 403)
        csrf = {'X-CSRF-Token': self.client.get_cookie('csrf_token').value}
        r = self.client.post('/api/torqa/erori', json=raport(platforma='web'), headers=csrf)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(self.client.get('/api/torqa/erori').status_code, 200)

    # ----------------------------------------------------------------------- plafonul

    def test_la_plin_o_amprenta_noua_scoate_cea_mai_veche_inchisa_iar_fara_inchise_da_429(self):
        self.patch(torqa_erori, 'MAX_AMPRENTE', 3)
        fps = ['%016x' % i for i in range(1, 6)]
        for fp in fps[:3]:
            self.trimite_ok(fp=fp)
            self.trece(minutes=1)
        r = self.trimite(fp=fps[3])
        self.assertEqual(r.status_code, 429, r.get_data(as_text=True))
        self.assertEqual(len(self.lista_ok()['erori']), 3)
        self.assertEqual(self.stare(fps[1], {'stare': 'inchis'}).status_code, 200)
        self.assertEqual(self.stare(fps[2], {'stare': 'inchis'}).status_code, 200)
        self.assertEqual(self.trimite(fp=fps[3]).status_code, 200)
        self.assertEqual({e['fp'] for e in self.lista_ok()['erori']}, {fps[0], fps[2], fps[3]})
        # o amprenta deja cunoscuta nu cere loc
        self.assertEqual(self.trimite_ok(fp=fps[0])['nr'], 2)

    # ----------------------------------------------------------------------- starile

    def test_ciclul_nou_in_reparat_inchis(self):
        self.trimite_ok()
        self.trece(minutes=10)
        r = self.stare(FP, {'stare': 'in_reparat', 'job': 'task_42'})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        e = r.get_json()['eroare']
        self.assertTrue(r.get_json()['schimbat'])
        self.assertEqual((e['stare'], e['job'], e['job_la'], e['inchis_la']), ('in_reparat', 'task_42', '2026-11-28T09:10:00Z', None))
        self.trece(hours=3)
        e = self.stare(FP, {'stare': 'inchis'}).get_json()['eroare']
        self.assertEqual((e['stare'], e['job'], e['job_la'], e['inchis_la']),
                         ('inchis', 'task_42', '2026-11-28T09:10:00Z', '2026-11-28T12:10:00Z'))
        e = self.stare(FP, {'stare': 'nou'}).get_json()['eroare']
        self.assertEqual((e['stare'], e['job'], e['job_la'], e['inchis_la']), ('nou', None, None, None))
        self.assertEqual(self.lista_ok()['numarate'], {'nou': 1, 'in_reparat': 0, 'inchis': 0})

    def test_aceeasi_stare_de_doua_ori_nu_scrie_nimic(self):
        self.trimite_ok()
        self.stare(FP, {'stare': 'in_reparat', 'job': 'j1'})
        inainte = self.brut()
        self.trece(hours=1)
        r = self.stare(FP, {'stare': 'in_reparat', 'job': 'j1'})
        self.assertEqual((r.status_code, r.get_json()['schimbat']), (200, False))
        self.assertEqual(self.brut(), inainte)
        r = self.stare(FP, {'stare': 'nou'})
        r = self.stare(FP, {'stare': 'nou'})
        self.assertFalse(r.get_json()['schimbat'])

    def test_corpuri_de_stare_gresite_si_amprente_necunoscute(self):
        self.trimite_ok()
        inainte = self.brut()
        for nume, corp in (('lipseste stare', {}), ('stare necunoscuta', {'stare': 'gata'}), ('in_reparat fara job', {'stare': 'in_reparat'}),
                           ('job cu spatiu', {'stare': 'in_reparat', 'job': 'a b'}), ('job numar', {'stare': 'in_reparat', 'job': 7}),
                           ('camp in plus', {'stare': 'inchis', 'x': 1}), ('lista', ['inchis'])):
            with self.subTest(nume):
                self.assertEqual(self.stare(FP, corp).status_code, 400)
        self.assertEqual(self.stare(FP2, {'stare': 'inchis'}).status_code, 404)
        self.assertEqual(self.stare('nu-e-hex', {'stare': 'inchis'}).status_code, 400)
        self.assertEqual(self.brut(), inainte)

    def test_lista_filtrata_pe_stare_iar_o_stare_necunoscuta_da_400(self):
        self.trimite_ok()
        self.trimite_ok(fp=FP2)
        self.stare(FP2, {'stare': 'in_reparat', 'job': 'j'})
        self.assertEqual([e['fp'] for e in self.lista_ok(stare='nou')['erori']], [FP])
        self.assertEqual([e['fp'] for e in self.lista_ok(stare='in_reparat')['erori']], [FP2])
        self.assertEqual(self.lista(stare='gata').status_code, 400)

    # ----------------------------------------------------------------------- limitele pe token

    def test_limitele_implicite_sunt_30_pe_ora_si_10_noi_pe_zi(self):
        self.assertEqual((torqa_erori.MAX_RAPORTARI_ORA, torqa_erori.MAX_AMPRENTE_NOI_ZI), (30, 10))
        self.assertEqual((torqa_erori.limita_raport.fereastra, torqa_erori.limita_noi.fereastra), (3600, 86400))
        self.assertNotEqual(torqa_erori.limita_raport.cale, torqa_erori.limita_noi.cale)

    def test_peste_limita_de_raportari_429_fara_scriere_iar_fereastra_expira(self):
        self.patch(torqa_erori.limita_raport, 'limita', 5)
        for _ in range(5):
            self.trimite_ok()
        inainte = self.brut()
        r = self.trimite()
        self.assertEqual(r.status_code, 429, r.get_data(as_text=True))
        self.assertEqual(self.brut(), inainte)
        self.assertEqual(self.lista_ok()['erori'][0]['nr'], 5)
        acum = ratelimit.time.time()
        with mock.patch.object(ratelimit.time, 'time', lambda: acum + 3601):
            self.assertEqual(self.trimite_ok()['nr'], 6)

    def test_fiecare_token_are_numaratoarea_lui(self):
        self.patch(torqa_erori.limita_raport, 'limita', 2)
        self.trimite_ok()
        self.trimite_ok()
        self.assertEqual(self.trimite().status_code, 429)
        self.assertEqual(self.trimite(token=DEVICE).status_code, 200, 'dispozitivul nu plateste pentru masina')
        self.assertEqual(self.trimite(token=DEVICE).status_code, 200)
        self.assertEqual(self.trimite(token=DEVICE).status_code, 429)

    def test_un_token_furat_nu_poate_crea_mai_mult_de_10_amprente_noi_pe_zi(self):
        self.patch(torqa_erori.limita_noi, 'limita', 3)
        for i in range(1, 4):
            self.trimite_ok(fp='%016x' % i)
        inainte = self.brut()
        r = self.trimite(fp='%016x' % 4, token=DEVICE)
        self.assertEqual(r.status_code, 200, 'dispozitivul are numaratoarea lui, nu a masinii')
        for i in range(5, 8):
            self.trimite(fp='%016x' % i, token=DEVICE)
        self.assertEqual(self.trimite(fp='%016x' % 99, token=DEVICE).status_code, 429)
        self.assertNotIn('%016x' % 99, json.loads(self.brut()))
        self.assertEqual(sorted(json.loads(self.brut())), ['%016x' % i for i in (1, 2, 3, 4, 5, 6)])
        self.assertNotEqual(self.brut(), inainte)
        # o amprenta deja cunoscuta nu consuma din limita celor noi
        self.assertEqual(self.trimite(fp='%016x' % 1, token=DEVICE).status_code, 200)
        self.assertEqual(self.trimite(fp='%016x' % 1).status_code, 200)

    # ----------------------------------------------------------------------- redeschiderea

    def test_amprenta_inchisa_care_reapare_intr_o_versiune_noua_revine_nou_cu_istoricul(self):
        self.trimite_ok(versiune='1.0.1')
        self.stare(FP, {'stare': 'in_reparat', 'job': 'task_7'})
        self.trece(hours=2)
        self.stare(FP, {'stare': 'inchis'})
        self.trece(hours=1)
        # aceeasi versiune (un telefon care n-a primit reparatia): ramane inchisa, doar se numara
        r = self.trimite_ok(versiune='1.0.1')
        self.assertEqual((r['redeschisa'], r['nr']), (False, 2))
        self.assertEqual(self.lista_ok()['erori'][0]['stare'], 'inchis')
        # versiune noua: reparatia n-a tinut
        r = self.trimite_ok(versiune='1.0.2')
        self.assertEqual((r['redeschisa'], r['nr'], r['nou']), (True, 3, False))
        e = self.lista_ok()['erori'][0]
        self.assertEqual((e['stare'], e['inchideri'], e['redeschideri'], e['redeschisa_la']), ('nou', 1, 1, '2026-11-28T12:00:00Z'))
        self.assertEqual((e['job'], e['job_la'], e['inchis_la']), ('task_7', '2026-11-28T09:00:00Z', '2026-11-28T11:00:00Z'))
        self.assertEqual(self.lista_ok(stare='nou')['numarate'], {'nou': 1, 'in_reparat': 0, 'inchis': 0})
        # a doua oara in aceeasi stare `nou`: nu mai e o redeschidere
        self.assertFalse(self.trimite_ok(versiune='1.0.3')['redeschisa'])
        # ciclul se poate repeta si numaratorile cresc
        self.stare(FP, {'stare': 'in_reparat', 'job': 'task_9'})
        self.stare(FP, {'stare': 'inchis'})
        self.assertTrue(self.trimite_ok(versiune='1.0.4')['redeschisa'])
        e = self.lista_ok()['erori'][0]
        self.assertEqual((e['inchideri'], e['redeschideri'], e['job']), (2, 2, 'task_9'))

    def test_o_amprenta_in_reparat_sau_nou_nu_se_redeschide_la_versiune_noua(self):
        self.trimite_ok(versiune='1.0.1')
        self.stare(FP, {'stare': 'in_reparat', 'job': 'j'})
        r = self.trimite_ok(versiune='1.0.2')
        self.assertEqual((r['redeschisa'], self.lista_ok()['erori'][0]['stare'], self.lista_ok()['erori'][0]['redeschideri']), (False, 'in_reparat', 0))

    # ----------------------------------------------------------------------- stocarea

    def test_lista_fara_fisier_e_goala(self):
        self.assertEqual(self.lista_ok(), {'v': 1, 'generat': '2026-11-28T09:00:00Z', 'total': 0,
                                           'numarate': {'nou': 0, 'in_reparat': 0, 'inchis': 0}, 'erori': []})

    def test_un_fisier_stricat_nu_da_500(self):
        os.makedirs(self.dir)
        with open(os.path.join(self.dir, 'erori.json'), 'wb') as fh:
            fh.write(b'{nu e json')
        self.assertEqual(self.lista_ok()['total'], 0)
        self.assertEqual(self.trimite_ok()['nr'], 1)

    def test_nu_ramane_niciun_tmp_si_fisierul_e_json_cu_cheia_amprentei(self):
        self.trimite_ok()
        self.trimite_ok()
        self.assertEqual(sorted(os.listdir(self.dir)), ['erori.json', 'erori.lock'])
        self.assertEqual(list(json.loads(self.brut())), [FP])

    def test_raportari_deodata_nu_pierd_numararea(self):
        self.trimite_ok()
        erori = []

        def lucru():
            try:
                for _ in range(5):
                    r = self.app_module.app.test_client().post('/api/torqa/erori', json=raport(), headers=self.bearer())
                    if r.status_code != 200:
                        erori.append(r.status_code)
            except Exception as e:                              # pragma: no cover
                erori.append(repr(e))

        fire = [threading.Thread(target=lucru) for _ in range(6)]
        for f in fire:
            f.start()
        for f in fire:
            f.join()
        self.assertEqual(erori, [])
        self.assertEqual(self.lista_ok()['erori'][0]['nr'], 31)
