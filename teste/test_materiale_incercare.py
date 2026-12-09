"""Incercarea esuata a colectorului: `PUT /api/materiale/incercare` si cheia `incercare` din `GET /api/materiale`.

Ce se pazeste, tacut daca se strica:
  - un corp valid se scrie ca `incercare.json` si se intoarce; cheile necunoscute se pierd; una mai noua o inlocuieste;
  - fiecare camp gresit da 400 cu calea lui si nu atinge fisierul;
  - fara token (sau cu tokenul de dispozitiv) nu scrie;
  - GET arata incercarea doar cand `la` e STRICT dupa `generat` (comparat ca data cu fus, nu ca text);
    mai veche, egala, lipsa sau stricata: `incercare: null`, tot 200;
  - o colectare reusita (PUT /api/materiale cu `generat` mai nou) ascunde incercarea singura;
  - snapshot-ul nu e atins de PUT-ul incercarii.
Directorul de pe disc e unul temporar.
"""

import json
import os
from datetime import datetime, timezone

from _aplicatia import DEVICE, FULL, CuAplicatia
from blueprints import materiale

GENERAT = '2026-12-09T08:02:11+02:00'
LA = '2026-12-09T13:00:05+02:00'


def incercare(**camp):
    return dict({'la': LA, 'rezultat': 'fara-retea', 'mesaj': 'VPN lipsa'}, **camp)


class Incercare(CuAplicatia):

    def setUp(self):
        super().setUp()
        self.dir = os.path.join(self.dir_temp(), 'materiale')
        self.patch(materiale, 'DIR_MATERIALE', self.dir)
        self.patch(materiale, '_acum', lambda: datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc))

    def pune(self, cuprins, token=FULL):
        return self.client.put('/api/materiale/incercare', json=cuprins, headers=self.bearer(token) if token else {})

    def pune_brut(self, brut, token=FULL):
        return self.client.put('/api/materiale/incercare', data=brut,
                               headers=dict(self.bearer(token), **{'Content-Type': 'application/json'}))

    def snapshot(self, generat=GENERAT):
        r = self.client.put('/api/materiale', json={'generat': generat, 'sursa': {}, 'proiecte': []},
                            headers=self.bearer())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

    def citeste(self, token=FULL):
        r = self.client.get('/api/materiale', headers=self.bearer(token))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def cale(self, nume='incercare.json'):
        return os.path.join(self.dir, nume)

    def octeti(self, nume='incercare.json'):
        with open(self.cale(nume), 'rb') as fh:
            return fh.read()

    # ----------------------------------------------------------------------- PUT valid

    def test_put_valid_se_scrie_si_se_intoarce(self):
        r = self.pune(incercare())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        asteptat = {'la': LA, 'rezultat': 'fara-retea', 'mesaj': 'VPN lipsa'}
        self.assertEqual(r.get_json(), {'ok': True, 'incercare': asteptat})
        with open(self.cale(), 'rb') as fh:
            self.assertEqual(json.loads(fh.read().decode('utf-8')), asteptat)
        self.assertEqual(os.listdir(self.dir), ['incercare.json'], 'fara fisiere temporare ramase')

    def test_mesajul_e_optional_taiat_si_gol_devine_null(self):
        for corp in ({'la': LA, 'rezultat': 'eroare'}, dict(incercare(), mesaj=None), dict(incercare(), mesaj='   ')):
            with self.subTest(corp=corp):
                r = self.pune(corp)
                self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
                self.assertEqual(r.get_json()['incercare'], {'la': LA, 'rezultat': corp['rezultat'], 'mesaj': None})
        r = self.pune(incercare(mesaj='  VPN lipsa \n'))
        self.assertEqual(r.get_json()['incercare']['mesaj'], 'VPN lipsa')

    def test_mesajul_de_300_de_caractere_trece(self):
        r = self.pune(incercare(mesaj='x' * 300))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(len(r.get_json()['incercare']['mesaj']), 300)

    def test_cheile_necunoscute_se_pierd(self):
        r = self.pune(incercare(extra='x', token='secret'))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(set(r.get_json()['incercare']), {'la', 'rezultat', 'mesaj'})
        self.assertNotIn(b'secret', self.octeti())

    def test_o_incercare_noua_o_inlocuieste_si_aceeasi_de_doua_ori_e_inofensiva(self):
        self.assertEqual(self.pune(incercare()).status_code, 200)
        self.assertEqual(self.pune(incercare()).status_code, 200)
        noua = incercare(la='2026-12-09T14:00:00+02:00', rezultat='eroare', mesaj='E100 nu raspunde')
        self.assertEqual(self.pune(noua).status_code, 200)
        with open(self.cale(), 'rb') as fh:
            self.assertEqual(json.loads(fh.read().decode('utf-8')), noua)

    def test_put_nu_atinge_snapshot_ul(self):
        self.snapshot()
        inainte = self.octeti('snapshot.json')
        self.assertEqual(self.pune(incercare()).status_code, 200)
        self.assertEqual(self.octeti('snapshot.json'), inainte)
        self.assertFalse(os.path.exists(self.cale('snapshot.prev.json')))

    # ----------------------------------------------------------------------- PUT invalid

    def test_la_lipsa_sau_gresit_da_400_cu_calea(self):
        gresite = ({'rezultat': 'eroare'}, incercare(la=None), incercare(la=''), incercare(la=12),
                   incercare(la='2026-12-09'), incercare(la='2026-12-09T13:00:05'),      # fara offset
                   incercare(la='2026-13-09T13:00:05+02:00'), incercare(la='nu e o data'))
        for corp in gresite:
            with self.subTest(la=corp.get('la', 'lipsa')):
                r = self.pune(corp)
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertTrue(r.get_json()['error'].startswith('la:'), r.get_json())
        self.assertFalse(os.path.exists(self.dir), 'un corp respins nu scrie nimic')

    def test_rezultat_gresit_da_400_cu_calea(self):
        for valoare in (None, '', 'ok', 'Eroare', 'fara_retea', 'fara-retea ', 1, True, ['eroare']):
            with self.subTest(rezultat=valoare):
                r = self.pune(incercare(rezultat=valoare))
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertTrue(r.get_json()['error'].startswith('rezultat:'), r.get_json())
        corp = incercare()
        del corp['rezultat']
        self.assertEqual(self.pune(corp).status_code, 400)
        self.assertFalse(os.path.exists(self.dir))

    def test_mesaj_prea_lung_sau_ne_text_da_400_cu_calea(self):
        for valoare in ('x' * 301, 5, True, ['a'], {'a': 1}):
            with self.subTest(mesaj=valoare):
                r = self.pune(incercare(mesaj=valoare))
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertTrue(r.get_json()['error'].startswith('mesaj:'), r.get_json())
        self.assertFalse(os.path.exists(self.dir))

    def test_corp_invalid_da_400_si_nu_atinge_incercarea_veche(self):
        self.pune(incercare())
        inainte = self.octeti()
        for brut in (b'{nu', b'', b'[]', b'"text"', b'null', b'\xff\xfe'):
            with self.subTest(brut=brut):
                self.assertEqual(self.pune_brut(brut).status_code, 400)
        self.assertEqual(self.pune(incercare(rezultat='x')).status_code, 400)
        self.assertEqual(self.octeti(), inainte)

    def test_corp_prea_mare_da_413(self):
        r = self.pune_brut(json.dumps(incercare(mesaj='x' * 5000)).encode('utf-8'))
        self.assertEqual(r.status_code, 413)
        self.assertFalse(os.path.exists(self.dir))

    # ----------------------------------------------------------------------- autentificarea

    def test_fara_token_sau_cu_token_gresit_401(self):
        self.assertEqual(self.pune(incercare(), token=None).status_code, 401)
        self.assertEqual(self.pune(incercare(), token='gresit').status_code, 401)
        self.assertFalse(os.path.exists(self.dir))

    def test_dispozitivul_nu_scrie(self):
        self.assertEqual(self.pune(incercare(), token=DEVICE).status_code, 401)
        self.assertFalse(os.path.exists(self.dir))
        from utils import device_token_denied
        for metoda in ('PUT', 'POST', 'DELETE'):
            self.assertTrue(device_token_denied(metoda, '/api/materiale/incercare'), metoda)
        self.assertFalse(device_token_denied('GET', '/api/materiale/incercare'))

    # ----------------------------------------------------------------------- GET

    def test_get_arata_incercarea_mai_noua_decat_generat(self):
        self.snapshot()
        self.pune(incercare())
        j = self.citeste()
        self.assertEqual(j['incercare'], {'la': LA, 'rezultat': 'fara-retea', 'mesaj': 'VPN lipsa'})
        self.assertEqual(j['generat'], GENERAT)
        self.assertEqual(self.citeste(DEVICE)['incercare'], j['incercare'], 'dispozitivul (Torqa) o citeste')

    def test_get_nu_arata_incercarea_mai_veche_sau_egala(self):
        self.snapshot()
        for la in ('2026-12-09T08:02:10+02:00', GENERAT, '2026-12-08T13:00:00+02:00'):
            with self.subTest(la=la):
                self.pune(incercare(la=la))
                self.assertIsNone(self.citeste()['incercare'])

    def test_get_compara_ca_date_cu_fus_nu_ca_text(self):
        self.snapshot(generat='2026-12-09T08:02:11+02:00')                       # = 06:02:11 UTC
        self.pune(incercare(la='2026-12-09T07:00:00Z'))                          # text „mai mare”, dar cu 58 min mai tarziu
        self.assertIsNotNone(self.citeste()['incercare'])
        self.pune(incercare(la='2026-12-09T09:00:00+04:00'))                     # text „mai mare”, dar 05:00 UTC: mai devreme
        self.assertIsNone(self.citeste()['incercare'])
        self.pune(incercare(la='2026-12-09T06:02:11Z'))                          # acelasi moment ca generat: egal
        self.assertIsNone(self.citeste()['incercare'])
        self.pune(incercare(la='2026-12-09T06:02:12Z'))                          # cu o secunda dupa
        self.assertIsNotNone(self.citeste()['incercare'])

    def test_get_fara_incercare_da_null(self):
        self.snapshot()
        j = self.citeste()
        self.assertIn('incercare', j)
        self.assertIsNone(j['incercare'])

    def test_o_colectare_reusita_mai_noua_ascunde_incercarea(self):
        self.snapshot()
        self.pune(incercare())
        self.assertIsNotNone(self.citeste()['incercare'])
        self.snapshot(generat='2026-12-09T13:05:00+02:00')
        self.assertIsNone(self.citeste()['incercare'])
        self.assertTrue(os.path.exists(self.cale()), 'fisierul ramane; doar GET-ul il ascunde')

    def test_get_fara_snapshot_arata_incercarea(self):
        j = self.citeste()
        self.assertIsNone(j['generat'])
        self.assertIsNone(j['incercare'])
        self.pune(incercare())
        j = self.citeste()
        self.assertIsNone(j['generat'])
        self.assertEqual(j['incercare']['rezultat'], 'fara-retea')

    def test_fisier_stricat_sau_cu_alta_forma_da_200_cu_null(self):
        self.snapshot()
        for continut in (b'{nu', b'', b'\xff\xfe', b'[]', b'null', b'{"la": "ieri", "rezultat": "eroare"}',
                         json.dumps(incercare(rezultat='altceva')).encode('utf-8')):
            with self.subTest(continut=continut):
                with open(self.cale(), 'wb') as fh:
                    fh.write(continut)
                j = self.citeste()
                self.assertIsNone(j['incercare'])
                self.assertEqual(j['generat'], GENERAT)

    def test_restul_raspunsului_ramane_neschimbat(self):
        self.snapshot()
        inainte = self.citeste()
        self.pune(incercare())
        dupa = self.citeste()
        inainte.pop('incercare')
        dupa.pop('incercare')
        self.assertEqual(inainte, dupa)
