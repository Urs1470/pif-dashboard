"""Calculatorul lui Torq si „Take over" (contractul `/api/asistent` v1.15, `blueprints/calculator.py`).

Ce se pazeste, tacut daca se strica:
  - `GET /api/asistent/calculator`: `browser` null fara `browser.json`, `urma` cel mult 12 (cele noi la sfarsit), `activ` doar cu un cadru de sub 30 s, `url` doar
    http(s), `preluare` cu `stare` si, cat e in curs, `id`, `origine`, `inceput`, `expira`; tokenul de masina citeste, fara autentificare 401;
  - `GET .../cadru`: JPEG cu `ETag: "<n>"` si `Cache-Control: private, no-store`, 304 la `If-None-Match`, 404 fara cadru sau cu un fisier care nu e JPEG;
  - `POST .../preluare`: refuza tokenul de MASINA cu 403 (conducatorul nu porneste preluari), 409 `deja_activ`, 503 `releu_indisponibil` cand releul nu asculta
    (nimic nu se scrie); raspunsul spune `releu_gata`; biletul are 43 de caractere, pe disc sta doar sha256 (`bilet.json`, drepturi 600, niciun fisier din
    director nu-l contine); `preluare/bilet` da un bilet nou si il inlocuieste pe cel vechi; din v1.15 NU mai exista 409 `torq_lucreaza` (Take over nu opreste turele);
  - `POST .../predare`: `gata` pune mesajul lui Ion cu `eveniment` (care trezeste conducatorul) DOAR daca releul a livrat telefonului cel putin un cadru
    (`releu.json`, acelasi `preluare_id`); fara cadre `gata` se poarta ca `renunt`; `renunt` nu pune nimic; `parola_neimpartita` doar cu
    `PIF_CALCULATOR_RELEU_VERIFICAT=1`; o retrimitere da acelasi raspuns fara mesaj nou; nicio comanda systemctl nu mai exista in modul;
  - `GET .../fir/noi` da mesajele si cat dureaza preluarea (v1.15); la 15 minute fara predare starea trece pe `oprit` si apare o singura intrebare a lui Torq;
  - la sfarsitul turei (`stare` gata|eroare) cadrul inghetat intra in fir ca atasament si `browser` pe ultimul mesaj al lui Torq din tura (sau pe un `info`);
  - serverul nu are nicio ruta care primeste un cadru: nicio PUT/DELETE, trei POST-uri care nu scriu `cadru.jpg`.
Directorul calculatorului si cel al asistentului sunt temporare, ascultarea releului e inlocuita (nicio proba nu deschide un port), ceasul e al testului.
"""

import io
import json
import os
import socket
import stat
import threading
import unittest
from datetime import timedelta
from unittest import mock

from _aplicatia import DEVICE, FULL
from blueprints import calculator
from test_asistent import Baza

RELEU_REAL = calculator.releu_ascultat                # inainte ca setUp sa il inlocuiasca
URL = '/api/asistent/calculator'
ORIGINE = 'https://www.emag.ro'
FRAME = b'\xff\xd8\xff\xe0JFIF-cadru-torq'


class Calculator(Baza):

    def setUp(self):
        super().setUp()
        self.calc = os.path.join(self.dir_temp(), 'calculator')           # nu exista: modulul il creeaza (700)
        self.patch(calculator, 'CALC_DIR', self.calc)
        os.environ.pop('PIF_CALCULATOR_RELEU_VERIFICAT', None)
        # Take over e oprit implicit pe server; testele rutelor lui il pornesc, `PreluareOprita` de mai jos il tine oprit
        os.environ['PIF_CALCULATOR_PRELUARE'] = '1'
        self.addCleanup(os.environ.pop, 'PIF_CALCULATOR_PRELUARE', None)
        self.releu_asculta = True
        self.patch(calculator, 'releu_ascultat', lambda: self.releu_asculta)

    # ----------------------------------------------------------------- ajutoare

    def avanseaza(self, **kw):
        self.acum = self.acum + timedelta(**kw)

    def cale(self, nume):
        return os.path.join(self.calc, nume)

    def cadru(self, n=1, vechime_s=0, frame=None, url='https://www.emag.ro/cart', titlu='Cos', urma=None, browser=True):
        """`cadru.jpg` si `browser.json` cum le scrie proxy-ul, cu data cadrului la `vechime_s` secunde inainte de ceasul testului."""
        os.makedirs(self.calc, exist_ok=True)
        with open(self.cale('cadru.jpg'), 'wb') as fh:
            fh.write(frame if frame is not None else FRAME + b'-%d' % n)
        t = (self.acum - timedelta(seconds=vechime_s)).timestamp()
        os.utime(self.cale('cadru.jpg'), (t, t))
        if browser:
            urma = urma if urma is not None else [{'la': '2026-11-22T07:59:00', 'text': 'Opened emag.ro/cart'}]
            with open(self.cale('browser.json'), 'w', encoding='utf-8') as fh:
                json.dump({'n': n, 'url': url, 'titlu': titlu, 'la': '2026-11-22T08:00:00', 'urma': urma}, fh)

    def stare_calc(self, token=DEVICE):
        r = self.client.get(URL, headers=self.h(token))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def preia(self, token=DEVICE, **corp):
        return self.client.post(URL + '/preluare', json=corp, headers=self.h(token))

    def preia_ok(self, **corp):
        r = self.preia(**corp)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()

    def bilet_nou(self, token=DEVICE):
        return self.client.post(URL + '/preluare/bilet', headers=self.h(token))

    def preda(self, token=DEVICE, **corp):
        return self.client.post(URL + '/predare', json=corp, headers=self.h(token))

    def preda_ok(self, **corp):
        r = self.preda(**corp)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def preia_cu_cadre(self, cadre=7, **corp):
        """O preluare la care telefonul a primit `cadre` cadre: `releu.json` cum il scrie releul (`stare: conectat`)."""
        r = self.preia_ok(**corp)
        self.scrie_releu(r['preluare']['id'], cadre)
        return r

    def scrie_releu(self, preluare_id, cadre, stare='conectat'):
        os.makedirs(self.calc, exist_ok=True)
        with open(self.cale('releu.json'), 'w', encoding='utf-8') as fh:
            json.dump({'preluare_id': preluare_id, 'stare': stare, 'cadre': cadre, 'la': '2026-11-22T08:00:30Z'}, fh)

    def fir(self):
        return self.vedere()['fir']

    def citeste_json(self, nume):
        with open(self.cale(nume), encoding='utf-8') as fh:
            return json.load(fh)

    def ion_preluat(self, vechime_min=0):
        """Un mesaj al lui Ion trecut pe `preluat` cu `vechime_min` minute in urma (o tura care ruleaza); ceasul revine la ACUM."""
        inainte = self.acum
        self.acum = inainte - timedelta(minutes=vechime_min)
        id_ = self.scrie_ion().get_json()['id']
        self.assertEqual(self.stare(id_, 'preluat').status_code, 200)
        self.acum = inainte
        return id_


# --------------------------------------------------------------------------- GET calculator si cadru

class Citire(Calculator):

    def test_fara_nimic_browser_null_si_preluare_oprita(self):
        r = self.client.get(URL, headers=self.h(DEVICE))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json(), {'browser': None, 'preluare': {'stare': 'oprit'}, 'permisiuni': ['browser', 'files', 'shell', 'memory']})
        self.assertEqual(r.headers['Cache-Control'], 'private, no-store')

    def test_fara_autentificare_401_pe_toate_rutele(self):
        for metoda, ruta in (('get', ''), ('get', '/cadru'), ('post', '/preluare'), ('post', '/preluare/bilet'), ('post', '/predare')):
            with self.subTest(ruta=ruta):
                self.assertEqual(self.client.open(URL + ruta, method=metoda.upper(), json={}).status_code, 401)
        self.assertEqual(self.client.get(URL, headers=self.h('gresit')).status_code, 401)

    def test_browser_cu_urma_taiata_la_12_si_activ_sub_30_s(self):
        urma = [{'la': '2026-11-22T07:%02d:00' % i, 'text': 'pas %d' % i} for i in range(20)]
        self.cadru(n=17, vechime_s=5, urma=urma)
        b = self.stare_calc()['browser']
        self.assertEqual((b['n'], b['url'], b['titlu'], b['la'], b['activ']), (17, 'https://www.emag.ro/cart', 'Cos', '2026-11-22T08:00:00', True))
        self.assertEqual([x['text'] for x in b['urma']], ['pas %d' % i for i in range(8, 20)], 'ultimele 12, cele noi la sfarsit')
        self.cadru(n=17, vechime_s=31)
        self.assertFalse(self.stare_calc()['browser']['activ'])
        self.cadru(n=17, vechime_s=29)
        self.assertTrue(self.stare_calc()['browser']['activ'])

    def test_url_necunoscut_si_caractere_de_control_nu_trec(self):
        self.cadru(url='javascript:alert(1)', titlu='Ti\x00tlu\x1b[31m\nrosu')
        b = self.stare_calc()['browser']
        self.assertIsNone(b['url'])
        self.assertNotRegex(b['titlu'], r'[\x00-\x1f]')

    def test_browser_json_stricat_sau_fara_n_da_null(self):
        os.makedirs(self.calc, exist_ok=True)
        for continut in ('nu e json', '[1, 2]', '{"n": "x"}', '{"n": true}', '{"n": -1}', '{"url": "https://x"}'):
            with self.subTest(continut=continut):
                with open(self.cale('browser.json'), 'w') as fh:
                    fh.write(continut)
                self.assertIsNone(self.stare_calc()['browser'])

    def test_masina_si_sesiunea_citesc_si_ele(self):
        self.cadru(n=3)
        self.assertEqual(self.stare_calc(FULL)['browser']['n'], 3)
        self.login()
        self.assertEqual(self.client.get(URL).status_code, 200)

    def test_capabilitatea_calculator_in_get_asistent(self):
        self.assertIn('calculator', self.vedere()['capabilitati'])

    def test_cadru_jpeg_cu_etag_si_304(self):
        r = self.client.get(URL + '/cadru', headers=self.h(DEVICE))
        self.assertEqual(r.status_code, 404)
        self.cadru(n=17)
        r = self.client.get(URL + '/cadru', headers=self.h(DEVICE))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data, FRAME + b'-17')
        self.assertEqual((r.mimetype, r.headers['ETag'], r.headers['Cache-Control']), ('image/jpeg', '"17"', 'private, no-store'))
        r = self.client.get(URL + '/cadru', headers=dict(self.h(DEVICE), **{'If-None-Match': '"17"'}))
        self.assertEqual((r.status_code, r.data, r.headers['ETag'], r.headers['Cache-Control']), (304, b'', '"17"', 'private, no-store'))
        r = self.client.get(URL + '/cadru', headers=dict(self.h(DEVICE), **{'If-None-Match': '"16"'}))
        self.assertEqual(r.status_code, 200)

    def test_un_fisier_care_nu_e_jpeg_nu_se_serveste(self):
        self.cadru(frame=b'<html>nu sunt o imagine</html>')
        self.assertEqual(self.client.get(URL + '/cadru', headers=self.h(DEVICE)).status_code, 404)


# --------------------------------------------------------------------------- preluarea

class Preluare(Calculator):

    def test_da_un_bilet_unic_si_arata_ca_releul_asculta(self):
        corp = self.preia_ok(origine=ORIGINE)
        self.assertIs(corp['releu_gata'], True)
        p = corp['preluare']
        self.assertEqual((p['stare'], p['origine']), ('pornire', ORIGINE))
        self.assertRegex(p['id'], r'p_[0-9a-f]{12}')
        self.assertEqual((p['inceput'], p['expira']), ('2026-11-22T08:00:00Z', '2026-11-22T08:15:00Z'))
        self.assertEqual((corp['releu'], corp['bilet_expira']), ('/releu/calculator', '2026-11-22T08:01:00Z'))
        self.assertEqual(len(corp['bilet']), 43)
        self.assertRegex(corp['bilet'], r'[A-Za-z0-9_-]{43}')
        self.assertEqual(self.stare_calc()['preluare'], p)
        self.assertEqual(sorted(corp), ['bilet', 'bilet_expira', 'preluare', 'releu', 'releu_gata'])

    def test_pe_disc_doar_amprenta_biletului_cu_drepturi_600(self):
        import hashlib
        corp = self.preia_ok()
        bilet = self.citeste_json('bilet.json')
        self.assertEqual(sorted(bilet), ['expira', 'folosit', 'preluare_id', 'sha256'])
        self.assertEqual(bilet['sha256'], hashlib.sha256(corp['bilet'].encode()).hexdigest())
        self.assertEqual((bilet['preluare_id'], bilet['expira'], bilet['folosit']), (corp['preluare']['id'], corp['bilet_expira'], False))
        for nume in ('bilet.json', 'preluare.json', 'calculator.lock'):
            self.assertEqual(stat.S_IMODE(os.stat(self.cale(nume)).st_mode), 0o600, nume)
        self.assertEqual(stat.S_IMODE(os.stat(self.calc).st_mode), 0o700)
        for nume in os.listdir(self.calc):
            with open(self.cale(nume), 'rb') as fh:
                self.assertNotIn(corp['bilet'].encode(), fh.read(), 'biletul nu sta in clar in %s' % nume)
        self.assertEqual(sorted(os.listdir(self.calc)), ['bilet.json', 'calculator.lock', 'preluare.json'], 'niciun .tmp ramas')

    def test_biletul_poarta_originea_logarii_pentru_releu(self):
        # releul deschide la prima conexiune pagina site-ului cerut (doar https, deja validat), nu fila ramasa din sesiunea lui Torq
        self.preia_ok(origine='https://www.emag.ro')
        self.assertEqual(self.citeste_json('bilet.json')['origine'], 'https://www.emag.ro')
        r = self.bilet_nou()
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual(self.citeste_json('bilet.json')['origine'], 'https://www.emag.ro', 'si biletul de reconectare')

    def test_biletul_nu_ajunge_in_log(self):
        with self.assertLogs('pif_dashboard', level='DEBUG') as jurnal:
            calculator.logger.warning('proba')
            corp = self.preia_ok()
            self.preia()                                                    # 409: un rand de log
        self.assertNotIn(corp['bilet'], '\n'.join(jurnal.output))

    def test_tokenul_de_masina_primeste_403_pe_rutele_de_preluare(self):
        for ruta, corp in (('/preluare', {}), ('/preluare/bilet', {}), ('/predare', {'motiv': 'gata'})):
            with self.subTest(ruta=ruta):
                r = self.client.post(URL + ruta, json=corp, headers=self.h(FULL))
                self.assertEqual(r.status_code, 403)
                self.assertEqual(r.get_json()['eroare'], 'doar_ion')
        self.assertFalse(os.path.exists(self.calc), 'un 403 nu scrie nimic')

    def test_nici_cu_o_preluare_deschisa_masina_nu_o_poate_atinge(self):
        self.preia_ok()
        for ruta, corp in (('/preluare', {}), ('/preluare/bilet', {}), ('/predare', {'motiv': 'gata'})):
            self.assertEqual(self.client.post(URL + ruta, json=corp, headers=self.h(FULL)).status_code, 403)
        self.assertEqual(self.stare_calc(FULL)['preluare']['stare'], 'pornire')

    def test_sesiunea_cu_csrf_preia_fara_csrf_nu(self):
        self.login()
        self.client.get(URL)
        r = self.client.post(URL + '/preluare', json={})
        self.assertEqual(r.status_code, 403, 'sesiunea cere CSRF')
        csrf = {'X-CSRF-Token': self.client.get_cookie('csrf_token').value}
        r = self.client.post(URL + '/preluare', json={}, headers=csrf)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))

    def test_a_doua_preluare_da_409_deja_activ_si_nu_schimba_biletul(self):
        self.preia_ok()
        inainte = self.citeste_json('bilet.json')
        r = self.preia()
        self.assertEqual((r.status_code, r.get_json()['eroare']), (409, 'deja_activ'))
        self.assertEqual(self.citeste_json('bilet.json'), inainte)

    def test_o_tura_in_curs_nu_mai_blocheaza_preluarea(self):
        # v1.12-v1.14: 409 `torq_lucreaza` cat un mesaj al lui Ion era `preluat` de sub 15 minute. Ion preia browserul, nu conducatorul: turele merg, doar uneltele browserului
        # ale lui Torq primesc 503 de la proxy.
        for vechime_min in (0, 5, 16):
            with self.subTest(vechime_min=vechime_min):
                self.ion_preluat(vechime_min=vechime_min)
                r = self.preia()
                self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
                self.preda_ok(motiv='renunt')

    def test_nu_exista_codul_torq_lucreaza(self):
        with open(calculator.__file__, encoding='utf-8') as fh:
            sursa = fh.read()
        self.assertNotIn("'torq_lucreaza'", sursa)
        self.assertFalse(hasattr(calculator, 'TORQ_LUCREAZA_S'))

    def test_mesajele_noi_sau_terminate_nu_blocheaza(self):
        self.scrie_ion()                                                    # nou
        gata = self.scrie_ion().get_json()['id']
        self.stare(gata, 'gata')
        self.assertEqual(self.preia().status_code, 201)

    def test_releul_care_nu_asculta_da_503_fara_stare_si_fara_bilet(self):
        self.releu_asculta = False
        r = self.preia()
        self.assertEqual((r.status_code, r.get_json()['eroare']), (503, 'releu_indisponibil'))
        self.assertEqual(self.stare_calc()['preluare'], {'stare': 'oprit'})
        self.assertFalse(os.path.exists(self.cale('bilet.json')), 'biletul unei preluari picate nu ramane')
        self.assertFalse(os.path.exists(self.cale('preluare.json')), 'nici starea')
        self.releu_asculta = True
        self.assertEqual(self.preia().status_code, 201, 'dupa 503 se poate reincerca')

    def test_biletul_nou_spune_si_el_daca_releul_asculta(self):
        self.preia_ok()
        self.assertIs(self.bilet_nou().get_json()['releu_gata'], True)
        self.releu_asculta = False
        r = self.bilet_nou()
        self.assertEqual(r.status_code, 201, 'reconectarea nu se refuza: telefonul incearca si primeste eroarea releului')
        self.assertIs(r.get_json()['releu_gata'], False)

    def test_corp_strict(self):
        for corp in ({'x': 1}, {'origine': 5}, {'origine': 'http://www.emag.ro'}, {'origine': 'https://www.emag.ro/cos'},
                     {'origine': 'https://user:parola@emag.ro'}, {'origine': 'https://emag.ro:99999'}, {'origine': 'https://e mag.ro'},
                     {'origine': 'https://-emag.ro'}, {'origine': 'https://emag..ro'}, {'origine': 'https://emag.\nro'}, {'origine': 'https://' + 'a' * 400}):
            with self.subTest(corp=corp):
                r = self.preia(**corp)
                self.assertEqual((r.status_code, r.get_json()['eroare']), (400, 'corp_invalid'), r.get_data(as_text=True))
        self.assertEqual(self.client.post(URL + '/preluare', data='[1]', headers=dict(self.h(DEVICE), **{'Content-Type': 'application/json'})).status_code, 400)
        self.assertEqual(self.client.post(URL + '/preluare', data='{', headers=dict(self.h(DEVICE), **{'Content-Type': 'application/json'})).status_code, 400)
        self.assertEqual(self.stare_calc()['preluare'], {'stare': 'oprit'})

    def test_originea_se_normalizeaza_si_corpul_poate_lipsi(self):
        self.assertEqual(self.preia_ok(origine=' HTTPS://WWW.Emag.RO/ ')['preluare']['origine'], ORIGINE)
        self.preda_ok(motiv='renunt')
        self.assertEqual(self.preia_ok(origine='https://shop.example.com:8443')['preluare']['origine'], 'https://shop.example.com:8443')
        self.preda_ok(motiv='renunt')
        r = self.client.post(URL + '/preluare', headers=self.h(DEVICE))
        self.assertEqual(r.status_code, 201)
        self.assertIsNone(r.get_json()['preluare']['origine'])

    def test_bilet_nou_il_inlocuieste_pe_cel_vechi(self):
        import hashlib
        primul = self.preia_ok()
        self.avanseaza(seconds=40)
        r = self.bilet_nou()
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        al_doilea = r.get_json()
        self.assertNotEqual(al_doilea['bilet'], primul['bilet'])
        self.assertEqual((len(al_doilea['bilet']), al_doilea['releu'], al_doilea['bilet_expira']), (43, '/releu/calculator', '2026-11-22T08:01:40Z'))
        self.assertIs(al_doilea['releu_gata'], True)
        self.assertEqual(al_doilea['preluare']['id'], primul['preluare']['id'])
        self.assertEqual(self.citeste_json('bilet.json')['sha256'], hashlib.sha256(al_doilea['bilet'].encode()).hexdigest())
        for nume in os.listdir(self.calc):
            with open(self.cale(nume), 'rb') as fh:
                continut = fh.read()
            self.assertNotIn(primul['bilet'].encode(), continut)
            self.assertNotIn(al_doilea['bilet'].encode(), continut)
        self.assertEqual(stat.S_IMODE(os.stat(self.cale('bilet.json')).st_mode), 0o600)

    def test_bilet_nou_fara_preluare_da_409(self):
        r = self.bilet_nou()
        self.assertEqual((r.status_code, r.get_json()['eroare']), (409, 'nu_e_preluare'))
        self.assertFalse(os.path.exists(self.cale('bilet.json')))
        self.preia_ok()
        self.preda_ok(motiv='renunt')
        self.assertEqual(self.bilet_nou().status_code, 409)

    def test_pornire_trece_pe_activ_cand_releul_a_folosit_biletul(self):
        self.preia_ok()
        self.assertEqual(self.stare_calc()['preluare']['stare'], 'pornire')
        b = self.citeste_json('bilet.json')
        b['folosit'] = True                                                 # asa il marcheaza releul cand telefonul se leaga
        with open(self.cale('bilet.json'), 'w') as fh:
            json.dump(b, fh)
        self.assertEqual(self.stare_calc()['preluare']['stare'], 'activ')
        self.assertEqual(self.bilet_nou().status_code, 201)                 # reconectare: biletul nou are `folosit: false`...
        self.assertEqual(self.stare_calc()['preluare']['stare'], 'activ', '...dar preluarea ramane activa')

    def test_o_preluare_nu_e_atinsa_de_un_bilet_folosit_al_alteia(self):
        self.preia_ok()
        b = self.citeste_json('bilet.json')
        b.update(folosit=True, preluare_id='p_altul')
        with open(self.cale('bilet.json'), 'w') as fh:
            json.dump(b, fh)
        self.assertEqual(self.stare_calc()['preluare']['stare'], 'pornire')


# --------------------------------------------------------------------------- mesajele noi ale conducatorului

class FirNoi(Calculator):

    def test_fir_noi_da_mesajele_si_cat_preluarea_e_in_curs(self):
        # v1.12-v1.14 dadea `[]` cat dura preluarea; din v1.15 Take over nu opreste conducatorul
        ion = self.scrie_ion().get_json()['id']
        self.assertEqual([m['id'] for m in self.noi()], [ion])
        corp = self.preia_ok()
        self.assertEqual([m['id'] for m in self.noi()], [ion])
        self.assertEqual([m['id'] for m in self.client.get('/api/asistent/fir/noi', headers=self.h(FULL)).get_json()], [ion])
        b = self.citeste_json('bilet.json')
        b['folosit'] = True
        with open(self.cale('bilet.json'), 'w') as fh:
            json.dump(b, fh)
        self.assertEqual(self.stare_calc()['preluare']['stare'], 'activ')
        self.assertEqual([m['id'] for m in self.noi()], [ion], 'si cat e `activ`')
        self.assertEqual(corp['preluare']['stare'], 'pornire')

    def test_dupa_predare_conducatorul_primeste_mesajele_si_pe_cel_de_predare(self):
        ion = self.scrie_ion().get_json()['id']
        self.preia_cu_cadre(origine=ORIGINE)
        self.scrie_ion(text='scris in timpul preluarii')
        predare = self.preda_ok(motiv='gata')['mesaj']['id']
        noi = self.noi()
        self.assertEqual([m['id'] for m in noi][0], ion)
        self.assertEqual(len(noi), 3)
        self.assertEqual(noi[-1]['id'], predare)
        self.assertEqual(noi[-1]['eveniment']['fel'], 'predare')

    def test_dupa_renunt_mesajele_ajung_la_conducator(self):
        ion = self.scrie_ion().get_json()['id']
        self.preia_ok()
        self.preda_ok(motiv='renunt')
        self.assertEqual([m['id'] for m in self.noi()], [ion])


# --------------------------------------------------------------------------- predarea

class Predare(Calculator):

    def test_gata_cu_cadre_livrate_pune_mesajul_lui_ion_cu_eveniment(self):
        self.preia_cu_cadre(origine=ORIGINE)
        self.avanseaza(minutes=3)
        r = self.preda_ok(motiv='gata')
        self.assertEqual(r['preluare'], {'stare': 'oprit'})
        m = r['mesaj']
        self.assertEqual((m['cine'], m['tip'], m['stare'], m['via']), ('ion', 'mesaj', 'nou', 'dispozitiv'))
        self.assertEqual(m['text'], 'I logged in on www.emag.ro. Go on where you stopped.')
        self.assertEqual(m['loc'], 'chat', 'v1.14: linia lui Ion de la predare e in chat')
        self.assertEqual(m['eveniment'], {'fel': 'predare', 'origine': ORIGINE, 'la': '2026-11-22T08:03:00Z', 'parola_neimpartita': False})
        self.assertGreater(m['rev'], 0)
        self.assertEqual(self.stare_calc()['preluare'], {'stare': 'oprit'})
        self.assertFalse(os.path.exists(self.cale('bilet.json')), 'un bilet ramas nu are ce cauta dupa predare')
        in_fir = [x for x in self.fir() if x['id'] == m['id']][0]
        self.assertEqual(in_fir['eveniment'], m['eveniment'])
        self.assertEqual(in_fir['stare'], 'nou', 'il preia conducatorul ca pe orice mesaj')
        self.assertNotIn('calculator_preluare', in_fir)

    def test_mesajele_obisnuite_nu_au_cheile_browser_si_eveniment(self):
        self.scrie_ion()
        self.scrie_asistent()
        for m in self.fir():
            self.assertNotIn('browser', m)
            self.assertNotIn('eveniment', m)

    def test_originea_din_predare_o_inlocuieste_pe_cea_de_la_preluare(self):
        self.preia_cu_cadre(origine=ORIGINE)
        m = self.preda_ok(motiv='gata', origine='https://www.altex.ro')['mesaj']
        self.assertEqual(m['eveniment']['origine'], 'https://www.altex.ro')
        self.assertIn('www.altex.ro', m['text'])

    def test_fara_nicio_origine_textul_nu_o_pomeneste(self):
        self.preia_cu_cadre()
        m = self.preda_ok(motiv='gata')['mesaj']
        self.assertEqual((m['text'], m['eveniment']['origine']), ('I logged in. Go on where you stopped.', None))

    def test_parola_neimpartita_doar_cu_steagul_de_mediu(self):
        for valoare, asteptat in ((None, False), ('', False), ('0', False), ('true', False), (' 1', False), ('1', True)):
            with self.subTest(valoare=valoare):
                os.environ.pop('PIF_CALCULATOR_RELEU_VERIFICAT', None)
                if valoare is not None:
                    os.environ['PIF_CALCULATOR_RELEU_VERIFICAT'] = valoare
                self.preia_cu_cadre(origine=ORIGINE)
                m = self.preda_ok(motiv='gata')['mesaj']
                self.assertIs(m['eveniment']['parola_neimpartita'], asteptat)

    def test_renunt_nu_pune_mesaj_si_nu_trezeste_conducatorul(self):
        self.preia_ok(origine=ORIGINE)
        r = self.preda_ok(motiv='renunt')
        self.assertEqual(r, {'preluare': {'stare': 'oprit'}, 'mesaj': None})
        self.assertEqual(self.fir(), [])
        self.assertEqual(self.noi(), [])

    def test_predarea_merge_si_cat_telefonul_nu_s_a_legat_inca(self):
        self.preia_ok()
        self.assertEqual(self.stare_calc()['preluare']['stare'], 'pornire')
        self.assertEqual(self.preda_ok(motiv='renunt')['preluare'], {'stare': 'oprit'})

    def test_retrimiterea_da_acelasi_raspuns_fara_mesaj_nou(self):
        self.preia_cu_cadre(origine=ORIGINE)
        primul = self.preda_ok(motiv='gata')
        al_doilea = self.preda_ok(motiv='gata')
        self.assertEqual(al_doilea['mesaj'], primul['mesaj'])
        self.assertIs(al_doilea['repetat'], True)
        self.assertNotIn('repetat', primul)
        self.assertEqual(len([m for m in self.fir() if m['cine'] == 'ion']), 1)
        self.avanseaza(minutes=11)
        self.assertEqual(self.preda(motiv='gata').status_code, 409, 'dupa 10 minute nu mai e o retrimitere')

    def test_alt_motiv_dupa_predare_da_409(self):
        self.preia_ok()
        self.preda_ok(motiv='gata')
        r = self.preda(motiv='renunt')
        self.assertEqual((r.status_code, r.get_json()['eroare']), (409, 'nu_e_preluare'))

    def test_fara_preluare_in_curs_409(self):
        r = self.preda(motiv='gata')
        self.assertEqual((r.status_code, r.get_json()['eroare']), (409, 'nu_e_preluare'))
        self.assertEqual(self.fir(), [])

    def test_corp_invalid(self):
        self.preia_ok()
        for corp in ({}, {'motiv': 'poate'}, {'motiv': 1}, {'motiv': None}, {'motiv': 'gata', 'text': 'x'}, {'motiv': 'gata', 'origine': 'ftp://x'},
                     {'motiv': ['gata']}):
            with self.subTest(corp=corp):
                r = self.preda(**corp)
                self.assertEqual((r.status_code, r.get_json()['eroare']), (400, 'corp_invalid'))
        self.assertEqual(self.stare_calc()['preluare']['stare'], 'pornire')

    def test_gata_fara_cadre_livrate_se_poarta_ca_renunt(self):
        # releul n-a livrat nimic (telefonul n-a ajuns sa vada browserul): nicio linie „m-am logat", conducatorul nu e trezit; preluarea se inchide totusi
        corp = self.preia_ok(origine=ORIGINE)
        r = self.preda_ok(motiv='gata')
        self.assertEqual(r, {'preluare': {'stare': 'oprit'}, 'mesaj': None})
        self.assertEqual(self.stare_calc()['preluare'], {'stare': 'oprit'})
        self.assertEqual(self.fir(), [])
        self.assertEqual(self.noi(), [])
        self.assertFalse(os.path.exists(self.cale('bilet.json')))
        self.assertEqual(corp['preluare']['stare'], 'pornire')

    def test_cadrele_se_numara_doar_pe_preluarea_aceasta(self):
        for fel, scrie in (('fara fisier', None), ('cadre 0', lambda id_: self.scrie_releu(id_, 0)),
                           ('alta preluare', lambda id_: self.scrie_releu('p_altul', 50)),
                           ('incheiat fara cadre', lambda id_: self.scrie_releu(id_, 0, stare='incheiat')),
                           ('cadre negative', lambda id_: self.scrie_releu(id_, -3)),
                           ('cadre ca text', lambda id_: self.scrie_releu(id_, '5')),
                           ('cadre bool', lambda id_: self.scrie_releu(id_, True))):
            with self.subTest(fel):
                for nume in os.listdir(self.calc) if os.path.isdir(self.calc) else ():
                    if nume == 'releu.json':
                        os.remove(self.cale(nume))
                corp = self.preia_ok()
                if scrie:
                    scrie(corp['preluare']['id'])
                self.assertIsNone(self.preda_ok(motiv='gata')['mesaj'])
                self.assertEqual([m for m in self.fir() if m['cine'] == 'ion'], [])

    def test_un_singur_cadru_livrat_ajunge_pentru_linia_din_fir(self):
        for stare in ('conectat', 'incheiat'):                              # predarea poate veni inainte sau dupa ce telefonul s-a deconectat
            with self.subTest(stare=stare):
                corp = self.preia_ok()
                self.scrie_releu(corp['preluare']['id'], 1, stare=stare)
                m = self.preda_ok(motiv='gata')['mesaj']
                self.assertEqual((m['cine'], m['eveniment']['fel']), ('ion', 'predare'))

    def test_releul_si_comenzile_de_unitate_nu_mai_sunt_in_modul(self):
        with open(calculator.__file__, encoding='utf-8') as fh:
            sursa = fh.read()
        self.assertNotIn('import subprocess', sursa)
        self.assertNotIn('systemctl --user', sursa, 'pif-dashboard nu mai porneste si nu mai opreste nicio unitate')
        for nume in ('_unitate', 'EroareUnitate', 'UNITATE', '_opreste_unitatea_fara_zgomot', 'preluare_activa'):
            self.assertFalse(hasattr(calculator, nume), nume)

    def test_cererile_deodata_dau_un_singur_mesaj(self):
        self.preia_cu_cadre(origine=ORIGINE)
        rezultate = []

        def preda():
            with self.app_module.app.test_client() as c:
                rezultate.append(c.post(URL + '/predare', json={'motiv': 'gata'}, headers=self.h(DEVICE)))
        fire = [threading.Thread(target=preda) for _ in range(6)]
        for f in fire:
            f.start()
        for f in fire:
            f.join()
        self.assertEqual(sorted(r.status_code for r in rezultate), [200] * 6)
        self.assertEqual(len([r for r in rezultate if 'repetat' not in r.get_json()]), 1)
        self.assertEqual(len([m for m in self.fir() if m['cine'] == 'ion']), 1)


# --------------------------------------------------------------------------- expirarea

class Expirare(Calculator):

    def intrebari(self):
        return [m for m in self.fir() if m['tip'] == 'intrebare']

    def test_dupa_15_minute_starea_e_oprit_si_apare_o_singura_intrebare(self):
        self.preia_ok(origine=ORIGINE)
        self.avanseaza(minutes=14, seconds=59)
        self.assertEqual(self.stare_calc()['preluare']['stare'], 'pornire')
        self.assertEqual(self.intrebari(), [])
        self.avanseaza(seconds=1)
        self.assertEqual(self.stare_calc()['preluare'], {'stare': 'oprit'})
        q = self.intrebari()
        self.assertEqual(len(q), 1)
        self.assertEqual((q[0]['cine'], q[0]['text']), ('asistent', 'You left my browser without giving it back. Shall I go on?'))
        self.assertEqual([o['eticheta'] for o in q[0]['optiuni']], ['Go on', 'Not now'])
        self.assertEqual(q[0]['loc'], 'chat', 'v1.14: intrebarea de la expirare e in chat (Ion trebuie sa o vada)')
        self.assertEqual(len({o['id'] for o in q[0]['optiuni']}), 2)
        self.assertNotIn('calculator_preluare', q[0])
        self.assertFalse(os.path.exists(self.cale('bilet.json')))
        for _ in range(3):
            self.stare_calc()
            self.noi()
            self.avanseaza(minutes=1)
        self.assertEqual(len(self.intrebari()), 1, 'o singura data')

    def test_intrebarea_se_poate_raspunde_ca_orice_intrebare(self):
        self.preia_ok()
        self.avanseaza(minutes=16)
        self.stare_calc()
        q = self.intrebari()[0]
        r = self.client.post('/api/asistent/fir', json={'text': 'Go on', 'raspuns_la': q['id'], 'alegere': q['optiuni'][0]['id']}, headers=self.h(DEVICE))
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))

    def test_fir_noi_aplica_expirarea_chiar_daca_nu_citeste_nimeni_calculatorul(self):
        ion = self.scrie_ion().get_json()['id']
        self.preia_ok()
        self.assertEqual([m['id'] for m in self.noi()], [ion], 'fir/noi da mesajul si cat preluarea e in curs (v1.15)')
        self.avanseaza(minutes=16)
        self.assertEqual([m['id'] for m in self.noi()], [ion])
        self.assertEqual(len(self.intrebari()), 1)

    def test_o_noua_preluare_dupa_expirare_merge_si_expira_si_ea_o_data(self):
        self.preia_ok()
        self.avanseaza(minutes=16)
        self.preia_ok()
        self.assertEqual(len(self.intrebari()), 1, 'preluarea noua a inchis-o intai pe cea veche')
        self.avanseaza(minutes=16)
        self.stare_calc()
        self.assertEqual(len(self.intrebari()), 2, 'cate una pe preluare')

    def test_predarea_dupa_expirare_da_409(self):
        self.preia_ok()
        self.avanseaza(minutes=16)
        r = self.preda(motiv='gata')
        self.assertEqual((r.status_code, r.get_json()['eroare']), (409, 'nu_e_preluare'))
        self.assertEqual([m for m in self.fir() if m['cine'] == 'ion'], [])

    def test_un_bilet_nou_nu_prelungeste_preluarea(self):
        self.preia_ok()
        self.avanseaza(minutes=10)
        self.assertEqual(self.bilet_nou().status_code, 201)
        self.avanseaza(minutes=6)
        self.assertEqual(self.stare_calc()['preluare'], {'stare': 'oprit'})

    def test_scriere_picata_la_expirare_nu_dubleaza_intrebarea(self):
        self.preia_ok()
        self.avanseaza(minutes=16)
        reala = calculator._scrie_preluare
        picate = []

        def scriere_care_pica(st):
            if not picate:
                picate.append(1)
                raise OSError('disc plin')
            return reala(st)
        with mock.patch.object(calculator, '_scrie_preluare', scriere_care_pica):
            self.assertEqual(self.stare_calc()['preluare']['stare'], 'pornire', 'starea nu s-a putut scrie: se reia')
            self.assertEqual(len(self.intrebari()), 1, 'intrebarea s-a scris')
            self.assertEqual(self.stare_calc()['preluare'], {'stare': 'oprit'})
        self.assertEqual(len(self.intrebari()), 1, 'a doua trecere vede intrebarea si nu o mai scrie')

    def test_citiri_deodata_dupa_expirare_dau_o_singura_intrebare(self):
        self.preia_ok()
        self.avanseaza(minutes=16)
        stari = []
        fire = [threading.Thread(target=lambda: stari.append(calculator._vedere()['stare'])) for _ in range(8)]
        for f in fire:
            f.start()
        for f in fire:
            f.join()
        self.assertEqual(stari, ['oprit'] * 8)
        self.assertEqual(len(self.intrebari()), 1)


# --------------------------------------------------------------------------- cadrul inghetat la sfarsitul turei

class CadruInghetat(Calculator):

    def tura(self, text='Fa ceva in browser'):
        """Un mesaj al lui Ion preluat de conducator la ACUM (ceasul ramane la ACUM)."""
        id_ = self.scrie_ion(text=text).get_json()['id']
        self.assertEqual(self.stare(id_, 'preluat').status_code, 200)
        return id_

    def mesaj(self, id_):
        return [m for m in self.fir() if m['id'] == id_][0]

    def atasamente(self):
        d = os.path.join(self.dir, 'atasamente')
        return sorted(os.listdir(d)) if os.path.isdir(d) else []

    def urma(self, k):
        return [{'la': '2026-11-22T08:00:%02d' % i, 'text': 'pas %d' % i} for i in range(k)]

    def test_preluat_la_se_pune_cand_conducatorul_preia_mesajul(self):
        id_ = self.tura()
        rand = [r for r in self.randuri('fir.jsonl') if r['id'] == id_][0]
        self.assertEqual(rand['preluat_la'], '2026-11-22T08:00:00Z')
        self.assertNotIn('preluat_la', self.mesaj(id_), 'campul nu iese in contract')

    def test_ultimul_mesaj_al_lui_torq_din_tura_primeste_cardul(self):
        vechi = self.scrie_asistent(text='din tura de ieri').get_json()['id']
        self.avanseaza(minutes=1)
        ion = self.tura()
        self.avanseaza(seconds=10)
        self.cadru(n=9, url='https://www.emag.ro/cos', titlu='Cosul meu', urma=self.urma(9))
        self.avanseaza(seconds=10)
        primul = self.scrie_asistent(text='Am deschis cosul').get_json()['id']
        ultim = self.scrie_asistent(tip='raspuns', text='Gata, cosul e gol').get_json()['id']
        lucreaza = self.scrie_asistent(tip='lucreaza', text='Mai lucrez').get_json()['id']
        self.avanseaza(seconds=10)
        self.assertEqual(self.stare(ion, 'gata').status_code, 200)
        b = self.mesaj(ultim)['browser']
        self.assertEqual((b['url'], b['titlu']), ('https://www.emag.ro/cos', 'Cosul meu'))
        self.assertEqual([x['text'] for x in b['urma']], ['pas %d' % i for i in range(3, 9)], 'cel mult 6, cele noi la sfarsit')
        self.assertRegex(b['cadru'], r'a_[0-9a-f]{12}')
        self.assertEqual(set(b), {'cadru', 'url', 'titlu', 'urma'})
        for id_ in (vechi, primul, lucreaza, ion):
            self.assertNotIn('browser', self.mesaj(id_), 'doar ultimul mesaj, si nu cel `lucreaza`')
        self.assertEqual(self.atasamente(), [b['cadru'] + '.jpg'])
        a = self.client.get('/api/asistent/atasamente/%s' % b['cadru'], headers=self.h(DEVICE))
        self.assertEqual((a.status_code, a.mimetype, a.data), (200, 'image/jpeg', FRAME + b'-9'))
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.dir, 'atasamente', b['cadru'] + '.jpg')).st_mode), 0o600)

    def test_cadrul_e_inghetat_in_tura_nu_se_schimba_cand_proxy_scrie_altul(self):
        ion = self.tura()
        self.avanseaza(seconds=5)
        self.cadru(n=1)
        self.scrie_asistent(tip='raspuns', text='Gata')
        self.stare(ion, 'gata')
        browser = [m for m in self.fir() if m['cine'] == 'asistent'][0]['browser']
        self.cadru(n=2)
        a = self.client.get('/api/asistent/atasamente/%s' % browser['cadru'], headers=self.h(DEVICE))
        self.assertEqual(a.data, FRAME + b'-1')

    def test_eroare_ataseaza_si_ea_cadrul(self):
        ion = self.tura()
        self.avanseaza(seconds=5)
        self.cadru(n=4)
        ultim = self.scrie_asistent(tip='raspuns', text='Nu am reusit').get_json()['id']
        self.assertEqual(self.stare(ion, 'eroare', mesaj='a picat').status_code, 200)
        self.assertIn('browser', self.mesaj(ultim))

    def test_o_reincercare_a_aceleiasi_stari_nu_ataseaza_a_doua_oara(self):
        ion = self.tura()
        self.avanseaza(seconds=5)
        self.cadru(n=4)
        self.scrie_asistent(tip='raspuns', text='Gata')
        self.stare(ion, 'gata')
        self.assertEqual(self.stare(ion, 'gata').status_code, 200)
        self.assertEqual(len(self.atasamente()), 1)
        self.assertEqual(len([m for m in self.fir() if 'browser' in m]), 1)

    def test_fara_mesaj_al_lui_torq_in_tura_intra_un_mesaj_info_cu_browser(self):
        self.scrie_asistent(text='mesaj de dinaintea turei')
        self.avanseaza(minutes=1)
        ion = self.tura()
        self.avanseaza(seconds=5)
        self.cadru(n=6, urma=self.urma(2))
        self.avanseaza(seconds=5)
        self.stare(ion, 'gata')
        info = self.fir()[-1]
        self.assertEqual((info['cine'], info['tip'], info['raspuns_la'], info['text']), ('asistent', 'info', ion, 'My browser, as I left it.'))
        self.assertEqual(info['loc'], 'chat', 'v1.14: cardul inghetat al browserului e in chat')
        self.assertEqual([info['browser'][k] for k in ('url', 'titlu')], ['https://www.emag.ro/cart', 'Cos'])
        self.assertEqual(len(info['browser']['urma']), 2)
        self.assertNotIn('browser', self.fir()[0], 'mesajul de dinaintea turei ramane neatins')
        self.assertEqual(info['optiuni'], [])

    def test_doar_un_mesaj_lucreaza_in_tura_nu_il_primeste_pe_el(self):
        ion = self.tura()
        self.avanseaza(seconds=5)
        self.cadru(n=6)
        lucreaza = self.scrie_asistent(tip='lucreaza', text='Lucrez').get_json()['id']
        self.stare(ion, 'gata')
        self.assertNotIn('browser', self.mesaj(lucreaza))
        self.assertEqual(self.fir()[-1]['tip'], 'info')
        self.assertIn('browser', self.fir()[-1])

    def test_cadru_mai_vechi_decat_tura_nu_se_ataseaza(self):
        self.cadru(n=1, vechime_s=120)                                      # de dinaintea turei
        ion = self.tura()
        self.scrie_asistent(tip='raspuns', text='Gata fara browser')
        self.avanseaza(seconds=5)
        self.stare(ion, 'gata')
        self.assertEqual(self.atasamente(), [])
        self.assertEqual([m for m in self.fir() if 'browser' in m], [])
        self.assertEqual(len(self.fir()), 2, 'niciun mesaj info nou')

    def test_cadru_scris_in_aceeasi_secunda_cu_preluarea_nu_e_mai_nou(self):
        ion = self.tura()
        self.cadru(n=1, vechime_s=0)                                        # mtime == preluat_la
        self.stare(ion, 'gata')
        self.assertEqual(self.atasamente(), [])

    def test_fara_cadru_sau_cu_un_fisier_care_nu_e_jpeg_tura_se_incheie_normal(self):
        for continut in (None, b'nu e o imagine'):
            with self.subTest(continut=continut):
                for nume in os.listdir(self.calc) if os.path.isdir(self.calc) else ():
                    os.remove(self.cale(nume))
                ion = self.tura()
                self.avanseaza(seconds=5)
                if continut is not None:
                    self.cadru(frame=continut)
                self.avanseaza(seconds=5)
                self.assertEqual(self.stare(ion, 'gata').status_code, 200)
        self.assertEqual(self.atasamente(), [])

    def test_mesaj_ion_fara_preluat_foloseste_ts_ca_inceput_de_tura(self):
        self.cadru(n=1, vechime_s=60)                                       # inainte de mesaj: nu conteaza
        ion = self.scrie_ion().get_json()['id']
        self.assertEqual(self.stare(ion, 'gata').status_code, 200)
        self.assertEqual(self.atasamente(), [])
        ion = self.scrie_ion().get_json()['id']
        self.avanseaza(seconds=5)
        self.cadru(n=2)
        self.assertEqual(self.stare(ion, 'gata').status_code, 200)
        self.assertEqual(len(self.atasamente()), 1)

    def test_scrierea_firului_care_pica_nu_lasa_atasament(self):
        ion = self.tura()
        self.avanseaza(seconds=5)
        self.cadru(n=1)
        with self.comit_pica():
            r = self.stare(ion, 'gata')
        self.assertEqual(r.status_code, 500)
        self.assertEqual(self.atasamente(), [], 'fisierul scris inainte de COMMIT se scoate')
        self.assertEqual(self.mesaj(ion)['stare'], 'preluat', 'tranzitia nu s-a facut: conducatorul reincearca')
        self.assertEqual(self.stare(ion, 'gata').status_code, 200)
        self.assertEqual(len(self.atasamente()), 1)


# --------------------------------------------------------------------------- serverul nu primeste cadre

class FaraCadreDePreluare(Calculator):

    def test_blueprintul_are_doar_doua_citiri_si_trei_scrieri_fara_corp_de_imagine(self):
        reguli = [r for r in self.app_module.app.url_map.iter_rules() if r.endpoint.startswith('calculator.')]
        metode = {r.rule: sorted(r.methods - {'HEAD', 'OPTIONS'}) for r in reguli}
        self.assertEqual(metode, {URL: ['GET'], URL + '/cadru': ['GET'], URL + '/preluare': ['POST'],
                                  URL + '/preluare/bilet': ['POST'], URL + '/predare': ['POST']})

    def test_nicio_cerere_cu_o_imagine_nu_scrie_sau_schimba_cadrul(self):
        for ruta, metoda in ((URL + '/cadru', 'PUT'), (URL + '/cadru', 'POST'), (URL + '/cadru', 'DELETE'), (URL, 'PUT'), (URL, 'POST'), (URL + '/preluare', 'PUT')):
            with self.subTest(ruta=ruta, metoda=metoda):
                for token in (DEVICE, FULL):
                    r = self.client.open(ruta, method=metoda, data=FRAME, headers=dict(self.h(token), **{'Content-Type': 'image/jpeg'}))
                    self.assertEqual(r.status_code, 405)
        self.assertFalse(os.path.exists(self.cale('cadru.jpg')))
        self.cadru(n=1)
        with open(self.cale('cadru.jpg'), 'rb') as fh:
            inainte = fh.read()
        for ruta in ('/preluare', '/preluare/bilet', '/predare'):
            for corp in (FRAME, b'{"motiv": "gata", "cadru": "%s"}' % FRAME.hex().encode()):
                for tip in ('image/jpeg', 'application/json', 'application/octet-stream'):
                    self.client.post(URL + ruta, data=corp, headers=dict(self.h(DEVICE), **{'Content-Type': tip}))
        r = self.client.post(URL + '/predare', data={'motiv': 'gata', 'cadru': (io.BytesIO(FRAME), 'cadru.jpg')},
                            headers=self.h(DEVICE), content_type='multipart/form-data')
        self.assertIn(r.status_code, (400, 409))
        with open(self.cale('cadru.jpg'), 'rb') as fh:
            self.assertEqual(fh.read(), inainte)
        for nume in os.listdir(self.calc):
            if nume != 'cadru.jpg':
                with open(self.cale(nume), 'rb') as fh:
                    self.assertNotIn(FRAME[4:], fh.read(), 'niciun cadru trimis nu ajunge in %s' % nume)

    def test_codul_nu_scrie_cadru_jpg_nicaieri(self):
        with open(calculator.__file__, encoding='utf-8') as fh:
            sursa = fh.read()
        linii = [l for l in sursa.split('\n') if 'F_CADRU' in l]
        self.assertGreaterEqual(len(linii), 3)
        for linie in linii:
            self.assertRegex(linie, r"^F_CADRU = |os\.stat\(_cale\(F_CADRU\)\)|open\(_cale\(F_CADRU\), 'rb'\)|logger\.warning\(", 'F_CADRU doar definit, citit sau logat: %s' % linie)


# --------------------------------------------------------------------------- ascultarea releului

class AscultareaReleului(unittest.TestCase):
    """`releu_ascultat` adevarata, pe un port efemer de loopback (releul pe 27707 nu se atinge): True doar cand cineva asculta."""

    def setUp(self):
        self.srv = socket.socket()
        self.addCleanup(self.srv.close)
        self.srv.bind(('127.0.0.1', 0))
        self.srv.listen(1)
        self.port = self.srv.getsockname()[1]

    def test_adevarat_cat_asculta_cineva_si_fals_dupa(self):
        with mock.patch.object(calculator, 'RELEU_PORT', self.port):
            self.assertIs(RELEU_REAL(), True)
            self.srv.close()
            self.assertIs(RELEU_REAL(), False)

    def test_adresa_e_doar_loopback_si_portul_implicit_e_al_releului(self):
        self.assertEqual(calculator.RELEU_ADRESA, '127.0.0.1')
        self.assertEqual(calculator.RELEU_PORT, 27707)
        self.assertLessEqual(calculator.TIMP_RELEU_S, 1)

    def test_o_adresa_care_nu_raspunde_nu_blocheaza(self):
        with mock.patch.object(calculator.socket, 'create_connection', side_effect=TimeoutError('timp')):
            self.assertIs(RELEU_REAL(), False)


class PreluareOprita(Calculator):
    """Fara `PIF_CALCULATOR_PRELUARE=1` (implicit): rutele de preluare dau 503 `preluare_oprita`, nu scriu bilet, iar `capabilitati`
    nu spune `preluare`; citirea calculatorului (cardul, panoul) merge."""

    def setUp(self):
        super().setUp()
        os.environ.pop('PIF_CALCULATOR_PRELUARE', None)

    def test_preluarea_si_biletul_sunt_oprite(self):
        r = self.preia()
        self.assertEqual(r.status_code, 503, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['eroare'], 'preluare_oprita')
        r = self.bilet_nou()
        self.assertEqual(r.status_code, 503)
        self.assertFalse(os.path.exists(self.cale('bilet.json')), 'niciun bilet scris')

    def test_capabilitati_fara_preluare_si_cu_preluare(self):
        caps = self.client.get('/api/asistent', headers=self.h(DEVICE)).get_json()['capabilitati']
        self.assertIn('calculator', caps)
        self.assertNotIn('preluare', caps)
        os.environ['PIF_CALCULATOR_PRELUARE'] = '1'
        caps = self.client.get('/api/asistent', headers=self.h(DEVICE)).get_json()['capabilitati']
        self.assertIn('preluare', caps)

    def test_citirea_calculatorului_merge(self):
        r = self.client.get(URL, headers=self.h(DEVICE))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['preluare']['stare'], 'oprit')


class OriginePublica(Calculator):
    """Originea pe care o deschide Take over: doar un site public, niciodata un IP, `localhost`, un nume fara domeniu sau o retea locala (recenzia S2)."""

    def test_refuza_adrese_locale_si_ip(self):
        for rea in ('https://127.0.0.1', 'https://127.0.0.1:8443', 'https://localhost', 'https://localhost:5000', 'https://router',
                    'https://nas.local', 'https://x.internal', 'https://10.0.0.1', 'https://printer.lan', 'https://a.home.arpa', 'https://foo.localhost'):
            r = self.preia(origine=rea)
            self.assertEqual(r.status_code, 400, rea)

    def test_primeste_un_site_public(self):
        self.preia_ok(origine='https://www.emag.ro')
        self.assertEqual(self.citeste_json('bilet.json')['origine'], 'https://www.emag.ro')


if __name__ == '__main__':
    unittest.main()
