"""CORS ingust (cors.py): doar `GET /api/asistent/evenimente`, doar originile WebView-ului aplicatiei Torqa.

Ce se pazeste, tacut daca se strica:
  - preflight-ul de la `https://localhost` si `capacitor://localhost`: 204, fara autentificare si fara sa intre in limita de
    cereri, cu metoda, antetele cerute (Authorization, X-Torqa, Last-Event-ID, If-None-Match) si Max-Age;
  - o origine straina (alt port, alta schema, subdomeniu, `null`, prefix) nu primeste niciun antet CORS, nici la preflight,
    nici la GET; nu primeste niciodata `Allow-Credentials`;
  - raspunsul GET al originii permise poarta `Allow-Origin` exact, `Expose-Headers: ETag` si `Vary: Origin`, si pe 401;
  - nicio alta cale nu primeste antete CORS si preflight-ul ei ramane cel de dinainte (Flask: 200 cu `Allow`);
  - (fluxul care curge cu antetele pe el: `test_asistent.py`, clasa `EvenimenteV19`).
"""

from _aplicatia import DEVICE, CuAplicatia

CALE = '/api/asistent/evenimente'
PERMISE = ('https://localhost', 'capacitor://localhost')
STRAINE = ('http://localhost', 'https://localhost:8443', 'https://localhost.evil.example', 'https://evil.example',
           'https://pif.iupif.org', 'null', '', 'https://LOCALHOST', 'https://localhost/', 'capacitor://localhost:1')
CERUTE = 'authorization,x-torqa,last-event-id'


def _cors(r):
    """Antetele de raspuns care incep cu `Access-Control-`."""
    return {k: v for k, v in r.headers.items() if k.lower().startswith('access-control-')}


class CorsFluxEvenimente(CuAplicatia):

    def preflight(self, origine, cale=CALE, metoda='GET', antete=CERUTE):
        h = {'Origin': origine, 'Access-Control-Request-Method': metoda}
        if antete:
            h['Access-Control-Request-Headers'] = antete
        return self.client.options(cale, headers=h)

    def get(self, cale=CALE, **antete):
        """Un GET cu corpul citit pana la capat (fluxul fara fire se inchide singur cu `ocupat`)."""
        r = self.client.get(cale, headers=antete, environ_overrides={'wsgi.multithread': False})
        r.get_data()
        return r

    # ----- preflight

    def test_preflight_de_la_originile_permise_da_204_fara_autentificare(self):
        for origine in PERMISE:
            with self.subTest(origine=origine):
                r = self.preflight(origine)
                self.assertEqual(r.status_code, 204)
                self.assertEqual(r.get_data(), b'')
                self.assertEqual(r.headers['Access-Control-Allow-Origin'], origine)
                self.assertEqual(r.headers['Access-Control-Allow-Methods'], 'GET')
                self.assertEqual(r.headers['Access-Control-Allow-Headers'],
                                 'Authorization, X-Torqa, Last-Event-ID, If-None-Match')
                self.assertEqual(r.headers['Access-Control-Max-Age'], '600')
                self.assertIn('Origin', r.headers['Vary'])
                self.assertNotIn('Access-Control-Allow-Credentials', r.headers)

    def test_preflight_nu_tine_sesiune_si_nu_cere_csrf(self):
        r = self.preflight(PERMISE[0])
        self.assertEqual(r.status_code, 204)
        self.assertNotIn('Set-Cookie', r.headers)

    def test_preflight_nu_intra_in_limita_de_cereri(self):
        """Fara asta, a 61-a cerere pe minut ar primi 429 fara antete CORS: aplicatia ar vedea o eroare de retea."""
        for i in range(self.app_module._limita_identitate(None) + 15):
            self.assertEqual(self.preflight(PERMISE[0]).status_code, 204, 'cererea %d' % i)
        self.patch(self.app_module, 'check_rate_limit', lambda: False)
        self.assertEqual(self.preflight(PERMISE[0]).status_code, 204, 'nici cu limita epuizata')

    def test_preflight_pentru_alta_metoda_sau_fara_metoda_nu_primeste_antete(self):
        for metoda in ('POST', 'PUT', 'DELETE', 'get', ''):
            with self.subTest(metoda=metoda):
                self.assertEqual(_cors(self.preflight(PERMISE[0], metoda=metoda)), {})
        r = self.client.options(CALE, headers={'Origin': PERMISE[0]})
        self.assertEqual(_cors(r), {}, 'un OPTIONS fara Access-Control-Request-Method nu e preflight: ramane raspunsul Flask')
        self.assertEqual(r.status_code, 200)

    def test_preflight_de_la_origine_straina_nu_primeste_niciun_antet_cors(self):
        for origine in STRAINE:
            with self.subTest(origine=origine):
                r = self.preflight(origine)
                self.assertEqual(_cors(r), {})
                self.assertNotEqual(r.status_code, 204)

    def test_preflight_fara_origin_nu_primeste_antete(self):
        r = self.client.options(CALE, headers={'Access-Control-Request-Method': 'GET'})
        self.assertEqual(_cors(r), {})
        self.assertNotEqual(r.status_code, 204)

    # ----- GET

    def test_get_de_la_originile_permise_poarta_antetele(self):
        for origine in PERMISE:
            with self.subTest(origine=origine):
                r = self.get(Origin=origine, Authorization='Bearer ' + DEVICE)
                self.assertEqual(r.status_code, 200)
                self.assertEqual(_cors(r), {'Access-Control-Allow-Origin': origine, 'Access-Control-Expose-Headers': 'ETag'})
                self.assertIn('Origin', r.headers['Vary'])

    def test_401_poarta_si_el_antetele_ca_aplicatia_sa_vada_statusul(self):
        r = self.client.get(CALE, headers={'Origin': PERMISE[0]})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.headers['Access-Control-Allow-Origin'], PERMISE[0])

    def test_429_poarta_si_el_antetele(self):
        self.patch(self.app_module, 'check_rate_limit', lambda: False)
        r = self.client.get(CALE, headers={'Origin': PERMISE[0], 'Authorization': 'Bearer ' + DEVICE})
        self.assertEqual(r.status_code, 429)
        self.assertEqual(r.headers['Access-Control-Allow-Origin'], PERMISE[0])

    def test_get_de_la_origine_straina_sau_fara_origin_nu_primeste_antete_cors_dar_primeste_vary(self):
        for origine in STRAINE + (None,):
            with self.subTest(origine=origine):
                h = {'Authorization': 'Bearer ' + DEVICE}
                if origine is not None:
                    h['Origin'] = origine
                r = self.get(**h)
                self.assertEqual(_cors(r), {})
                self.assertIn('Origin', r.headers['Vary'], 'un cache nu are voie sa dea raspunsul unei origini alteia')

    def test_vary_pastreaza_ce_punea_deja_sesiunea(self):
        self.assertEqual(self.login().status_code, 200)
        r = self.get(Origin=PERMISE[0])
        self.assertEqual(r.status_code, 200)
        vary = [v.strip() for v in r.headers['Vary'].split(',')]
        self.assertIn('Origin', vary)
        self.assertIn('Cookie', vary)

    # ----- restul aplicatiei

    def test_alte_cai_nu_primesc_antete_cors_de_la_nicio_origine(self):
        cai = ('/api/healthz', '/api/asistent', '/api/asistent/fir', '/api/asistent/evenimente/', '/api/sync/snapshot',
               '/login', '/api/login')
        for cale in cai:
            for origine in PERMISE:
                with self.subTest(cale=cale, origine=origine):
                    r = self.get(cale, Origin=origine, Authorization='Bearer ' + DEVICE)
                    self.assertEqual(_cors(r), {})
                    self.assertNotIn('Origin', r.headers.get('Vary', ''))

    def test_preflight_pe_alte_cai_ramane_cel_de_dinainte(self):
        """Flask raspunde singur la OPTIONS cu 200 si `Allow`; nu 204 si nu antete CORS."""
        for cale in ('/api/asistent', '/api/asistent/fir', '/api/sync/snapshot', '/api/healthz'):
            with self.subTest(cale=cale):
                r = self.preflight(PERMISE[0], cale=cale)
                self.assertEqual(r.status_code, 200)
                self.assertEqual(_cors(r), {})
                self.assertIn('OPTIONS', r.headers['Allow'])
                self.assertNotIn('Origin', r.headers.get('Vary', ''))

    def test_metodele_de_scriere_pe_cale_nu_se_deschid(self):
        r = self.client.post(CALE, headers={'Origin': PERMISE[0], 'Authorization': 'Bearer ' + DEVICE})
        self.assertEqual(r.status_code, 405)
        self.assertNotIn('POST', r.headers['Allow'])
