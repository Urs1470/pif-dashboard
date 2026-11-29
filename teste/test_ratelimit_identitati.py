"""Limita generala de cereri pe IDENTITATE, nu pe adresa (`app.check_rate_limit`).

Pana pe 2026-11-29 toate cererile unui IP stateau intr-un cos de 60/minut. Demonii de pe masina serverului
(conducatorul, veghea, coada) vin toti de pe 127.0.0.1, deci se luau la intrecere intre ei si cu Torqa
(123 de 429 intr-o saptamana, cu un POST pierdut). Acum: tokenul de masina, cel de dispozitiv si sesiunea
lui Ion au fiecare cosul lor, tokenul de masina are limita de 10 ori mai mare, iar cererile fara
autentificare valida raman pe cosul anonim al IP-ului.

Se foloseste `GET /api/asistent` (o citire fara efecte, deschisa tuturor celor trei identitati) si
`RATE_LIMIT` mic, ca testul sa nu trimita sute de cereri.
"""

import os

from _aplicatia import DEVICE, FULL, CuAplicatia

RUTA = '/api/asistent'
ALT_IP = '198.51.100.7'


class Ceas:
    """Inlocuieste modulul `time` din `app`: doar `time()` conteaza pentru fereastra de un minut."""

    def __init__(self, t=1_000_000.0):
        self.t = t

    def time(self):
        return self.t

    def __getattr__(self, nume):
        import time
        return getattr(time, nume)


class LimitaPeIdentitate(CuAplicatia):

    def setUp(self):
        super().setUp()
        self.patch(self.app_module, 'RATE_LIMIT', 3)
        self.patch(self.app_module, 'RATE_LIMIT_MASINA', None)

    def cere(self, token=None, ip=None, sesiune=False, ruta=RUTA):
        """`sesiune=True`: clientul cu cookie-ul lui Ion (dupa `self.login()`); altfel un client curat,
        ca un cookie ramas sa nu schimbe identitatea (sesiunea are intaietate fata de Bearer)."""
        antete = self.bearer(token) if token else {}
        if ip:
            antete['CF-Connecting-IP'] = ip
        client = self.client if sesiune else self.app_module.app.test_client()
        return client.get(ruta, headers=antete)

    def statusuri(self, n, **kw):
        return [self.cere(**kw).status_code for _ in range(n)]

    # ------------------------------------------------------------------ cosurile sunt separate

    def test_anonimul_epuizat_nu_atinge_masina_dispozitivul_si_sesiunea(self):
        self.patch(self.app_module, 'RATE_LIMIT', 100)                  # intai logarea si sesiunea
        self.assertEqual(self.login().status_code, 200)
        self.patch(self.app_module, 'RATE_LIMIT', 3)
        self.app_module.rate_limit_store.clear()
        self.assertEqual(self.statusuri(4), [401, 401, 401, 429])
        self.assertEqual(self.cere(FULL).status_code, 200)
        self.assertEqual(self.cere(DEVICE).status_code, 200)
        self.assertEqual(self.cere(sesiune=True).status_code, 200, 'sesiunea lui Ion (clientul cu cookie)')

    def test_masina_epuizata_nu_atinge_dispozitivul_sesiunea_si_anonimul(self):
        self.patch(self.app_module, 'RATE_LIMIT', 100)
        self.assertEqual(self.login().status_code, 200)
        self.patch(self.app_module, 'RATE_LIMIT', 2)                    # masina: 20 pe minut
        self.app_module.rate_limit_store.clear()
        self.assertEqual(set(self.statusuri(20, token=FULL)), {200})
        self.assertEqual(self.cere(FULL).status_code, 429)
        self.assertEqual(self.cere(DEVICE).status_code, 200)
        self.assertEqual(self.cere(sesiune=True).status_code, 200, 'sesiune')
        self.assertEqual(self.cere().status_code, 401, 'anonim, cosul lui e gol')

    def test_dispozitivul_epuizat_nu_atinge_masina(self):
        self.assertEqual(self.statusuri(3, token=DEVICE), [200, 200, 200])
        self.assertEqual(self.cere(DEVICE).status_code, 429)
        self.assertEqual(self.cere(FULL).status_code, 200)

    def test_sesiunea_epuizata_nu_atinge_masina_si_dispozitivul(self):
        self.patch(self.app_module, 'RATE_LIMIT', 100)
        self.login()
        self.patch(self.app_module, 'RATE_LIMIT', 3)
        self.app_module.rate_limit_store.clear()
        self.assertEqual(self.statusuri(3, sesiune=True), [200, 200, 200])
        self.assertEqual(self.cere(sesiune=True).status_code, 429)
        self.assertEqual(self.cere(FULL).status_code, 200)
        self.assertEqual(self.cere(DEVICE).status_code, 200)

    def test_doua_demoni_pe_aceeasi_masina_nu_se_mai_inec_la_limita_de_60(self):
        """Cazul real: 127.0.0.1, acelasi token, zeci de cereri pe minut."""
        self.patch(self.app_module, 'RATE_LIMIT', 60)
        self.assertEqual(set(self.statusuri(200, token=FULL)), {200})

    # ------------------------------------------------------------------ limitele

    def test_masina_are_de_zece_ori_limita_implicita(self):
        self.assertEqual(self.app_module._limita_identitate('masina'), 30)
        self.assertEqual(self.app_module._limita_identitate('dispozitiv'), 3)
        self.assertEqual(self.app_module._limita_identitate('sesiune'), 3)
        self.assertEqual(self.app_module._limita_identitate(None), 3)
        self.patch(self.app_module, 'RATE_LIMIT', 60)
        self.assertEqual(self.app_module._limita_identitate('masina'), 600, 'implicit in productie: 600/minut')

    def test_pif_rate_limit_masina_din_mediu_are_prioritate(self):
        self.patch(self.app_module, 'RATE_LIMIT_MASINA', 5)
        self.assertEqual(self.statusuri(5, token=FULL), [200] * 5)
        r = self.cere(FULL)
        self.assertEqual(r.status_code, 429)
        self.assertEqual(r.headers['Retry-After'], '60')
        self.assertIn('Maximum 5 requests', r.get_json()['error'])

    def test_mesajul_429_anonim_spune_limita_anonima(self):
        self.statusuri(3)
        r = self.cere()
        self.assertEqual(r.status_code, 429)
        self.assertIn('Maximum 3 requests', r.get_json()['error'])

    # ------------------------------------------------------------------ ce nu e autentificare

    def test_un_bearer_gresit_ramane_pe_cosul_anonim(self):
        self.assertEqual(self.statusuri(3, token='gresit'), [401, 401, 401])
        self.assertEqual(self.cere('gresit').status_code, 429, 'nu primeste limita mare a masinii')
        self.assertEqual(self.cere(FULL).status_code, 200)

    def test_tokenul_de_dispozitiv_pe_o_ruta_interzisa_lui_ramane_anonim(self):
        # `device_token_denied`: fara identitate de dispozitiv aici, deci cosul anonim al IP-ului.
        self.assertEqual(self.statusuri(3, token=DEVICE, ruta='/api/backup'), [401, 401, 401])
        self.assertEqual(self.cere(DEVICE, ruta='/api/backup').status_code, 429)
        self.assertEqual(self.cere(DEVICE).status_code, 200, 'pe o ruta permisa, cosul lui de dispozitiv e intact')

    def test_un_val_anonim_nu_poate_umple_locul_unei_identitati(self):
        self.patch(self.app_module, '_RATE_MAX_IPS', 2)
        for ip in ('198.51.100.1', '198.51.100.2'):
            self.assertEqual(self.cere(ip=ip).status_code, 401)
        self.assertEqual(self.cere(ip='198.51.100.3').status_code, 429, 'magazia anonima e plina')
        self.assertEqual(self.cere(FULL, ip='198.51.100.3').status_code, 200)

    # ------------------------------------------------------------------ adresa, fereastra

    def test_aceeasi_identitate_de_pe_alta_adresa_are_alt_cos(self):
        self.assertEqual(self.statusuri(3, token=DEVICE), [200, 200, 200])
        self.assertEqual(self.cere(DEVICE).status_code, 429)
        self.assertEqual(self.cere(DEVICE, ip=ALT_IP).status_code, 200)

    def test_fereastra_de_un_minut_se_goleste(self):
        ceas = Ceas()
        self.patch(self.app_module, 'time', ceas)
        self.assertEqual(self.statusuri(3, token=DEVICE), [200, 200, 200])
        self.assertEqual(self.cere(DEVICE).status_code, 429)
        ceas.t += 59
        self.assertEqual(self.cere(DEVICE).status_code, 429)
        ceas.t += 2
        self.assertEqual(self.cere(DEVICE).status_code, 200)

    def test_cosurile_expirate_se_scot_din_memorie(self):
        ceas = Ceas()
        self.patch(self.app_module, 'time', ceas)
        self.patch(self.app_module, '_rate_last_evict', 0.0)
        self.cere(DEVICE)
        self.cere()
        self.assertEqual((len(self.app_module.rate_limit_store), len(self.app_module.rate_limit_store_identitati)), (1, 1))
        ceas.t += 125
        self.cere(FULL)
        self.assertEqual(list(self.app_module.rate_limit_store), [])
        self.assertEqual(list(self.app_module.rate_limit_store_identitati), [('masina', '127.0.0.1')])

    # ------------------------------------------------------------------ ce a ramas la fel

    def test_healthz_si_login_api_nu_intra_in_limita(self):
        for _ in range(10):
            self.assertEqual(self.client.get('/api/healthz').status_code in (200, 404), True)
        self.assertEqual(len(self.app_module.rate_limit_store), 0)

    def test_pin_ul_are_in_continuare_limita_lui_de_5_incercari(self):
        self.patch(self.app_module, 'RATE_LIMIT', 1000)
        self.patch(self.app_module, 'check_password_hash', lambda *_: False)
        statusuri = [self.client.post('/login', json={'pin': 'gresit'}).status_code for _ in range(7)]
        self.assertEqual(statusuri, [401] * 5 + [429] * 2)

    def test_mesajele_lui_ion_raman_la_30_pe_ora_cu_token_de_masina(self):
        """Limita de 600/minut a masinii nu atinge plafonul de 30 de mesaje pe ora al firului."""
        self.patch(self.app_module, 'RATE_LIMIT', 100)
        from blueprints import asistent
        director = os.path.join(self.dir_temp(), 'asistent')
        self.patch(asistent, 'DIR_ASISTENT', director)
        coduri = [self.client.post('/api/asistent/fir', json={'text': 'mesaj %d' % n}, headers=self.bearer(FULL)).status_code
                  for n in range(31)]
        self.assertEqual(coduri, [201] * 30 + [429])
