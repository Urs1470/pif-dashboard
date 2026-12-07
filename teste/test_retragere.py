"""Ce a plecat odata cu interfata veche a dashboardului (2026-10-03) nu mai raspunde.

Serverul e doar backend-ul Torqa: API-ul, loginul cu PIN si Torqa web la `/torqa/`. Testele de
aici pazesc retragerea: o ruta, un fisier sau un blueprint adus inapoi din greseala (un
`git checkout` din eticheta `inainte-de-retragere`, un merge) apare ca test picat, nu ca o
suprafata veche care renaste in tacere. Ce NU s-a retras e acoperit de testele lui
(`test_torqa_web`, `test_sync`, `test_login_next`, `scripts/test_suite.py`).
"""

import io
import os

from _aplicatia import DEVICE, CuAplicatia
from _baza import RADACINA


class NotificarilePushSiPlanulDeDepartament(CuAplicatia):
    """Rutele lor au plecat; randurile din `app_settings` raman (baza nu s-a atins)."""

    RUTE = (
        ('get', '/api/push/vapid-public'), ('post', '/api/push/subscribe'),
        ('post', '/api/push/unsubscribe'), ('post', '/api/push/tokens'),
        ('get', '/api/push/setari'), ('put', '/api/push/setari'), ('get', '/api/push/status'),
        ('post', '/api/push/test'), ('post', '/api/push/action'),
        ('get', '/api/settings/plan-departament'), ('put', '/api/settings/plan-departament'),
    )

    def test_rutele_dau_404_si_cu_token_de_masina(self):
        # Cu Bearer, fiindca o POST/PUT cu sesiune dar fara antet CSRF ar fi oprita de 403
        # inainte sa se afle ca ruta nu exista; aici vrem raspunsul de rutare.
        for metoda, cale in self.RUTE:
            with self.subTest(metoda=metoda, cale=cale):
                r = getattr(self.client, metoda)(cale, json={}, headers=self.bearer())
                self.assertEqual(r.status_code, 404)
                self.assertEqual(r.get_json(), {'error': 'Endpoint inexistent'})

    def test_nu_mai_exista_nicio_regula_pe_prefixele_plecate(self):
        reguli = [r.rule for r in self.app_module.app.url_map.iter_rules()]
        for prefix in ('/api/push/', '/api/settings/plan-departament'):
            self.assertEqual([r for r in reguli if r.startswith(prefix)], [], prefix)

    def test_politica_de_continut_implicita_nu_mai_deschide_cadre(self):
        # `frame-src` exista doar pentru planul de departament, incorporat in pagina /departament.
        csp = self.client.get('/login').headers['Content-Security-Policy']
        self.assertNotIn('frame-src', csp)
        self.assertNotIn('projectplan-powerpoint', csp)


class InterfataVeche(CuAplicatia):
    """SPA-ul Svelte, calculatorul public si tot ce le servea: radacina duce la Torqa web,
    restul dau 404. Raman: loginul, `/api/healthz`, `/service-worker.js` (retras)."""

    FISIERE_PLECATE = (
        '/calc', '/assets/index-abc123.js', '/favicon.svg', '/manifest.json', '/icon-192.png',
        '/icon-512.png', '/docs/abb-technical-guide.pdf', '/docs/standards/iec60034-1-extras.pdf',
        '/static/pdfjs/web/viewer.html', '/static/dist/index.html', '/api/me',
    )

    def test_radacina_duce_la_torqa_web_cu_sau_fara_sesiune(self):
        for autentificat in (False, True):
            if autentificat:
                self.assertEqual(self.login().status_code, 200)
            with self.subTest(autentificat=autentificat):
                r = self.client.get('/')
                self.assertEqual(r.status_code, 302)
                self.assertEqual(r.headers['Location'], '/torqa/')

    def test_fisierele_si_paginile_interfetei_vechi_dau_404(self):
        self.login()
        for cale in self.FISIERE_PLECATE:
            with self.subTest(cale=cale):
                self.assertEqual(self.client.get(cale).status_code, 404)

    def test_nici_fara_sesiune_nu_se_serveste_nimic_din_ele(self):
        for cale in self.FISIERE_PLECATE:
            with self.subTest(cale=cale):
                self.assertEqual(self.client.get(cale).status_code, 404)

    def test_politica_speciala_pentru_pdfjs_a_plecat_si_ea(self):
        csp = self.client.get('/static/pdfjs/web/viewer.html').headers['Content-Security-Policy']
        self.assertNotIn('wasm-unsafe-eval', csp)

    def test_service_workerul_vechi_e_inlocuit_de_cel_care_se_retrage(self):
        # Fara sesiune: browserul il cere singur, in fundal, oricand.
        r = self.client.get('/service-worker.js')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers['Content-Type'].split(';')[0], 'application/javascript')
        self.assertEqual(r.headers['Service-Worker-Allowed'], '/')
        self.assertEqual(r.headers['Cache-Control'], 'no-cache', 'browserul trebuie sa-l reverifice mereu')
        corp = r.get_data(as_text=True)
        r.close()
        with open(os.path.join(RADACINA, 'static', 'service-worker.js'), encoding='utf-8', newline='') as fh:
            self.assertEqual(corp.replace('\r\n', '\n'), fh.read().replace('\r\n', '\n'))
        self.assertIn('registration.unregister()', corp)
        for ramas in ("addEventListener('fetch'", "addEventListener('push'", 'caches.open', 'cache.put'):
            self.assertNotIn(ramas, corp)

    def test_loginul_si_healthz_raman(self):
        self.assertEqual(self.client.get('/login').status_code, 200)
        self.assertEqual(self.client.get('/api/healthz').status_code, 200)
        self.assertEqual(self.login().status_code, 200)
        r = self.client.get('/login', query_string={'next': '/torqa/'})
        self.assertEqual((r.status_code, r.headers['Location']), (302, '/torqa/'))


class PrevizualizarileAnonimeDeImport(CuAplicatia):
    """Ultimele doua rute fara login, mostenite de la calculatorul public: parsau un `.dcparamsbak`
    ABB si o arhiva STARTER si intorceau parametrii drive-ului. Au plecat pe 2026-10-03 (curatenia
    de dupa retragere), cu parserele din `scripts/parse_params/` care nu mai serveau nimic."""

    RUTE = ('/api/import-abb-multi/preview', '/api/import-archive/preview')

    def upload(self, cale, **extra):
        date = {'files': (io.BytesIO(b'PK\x03\x04'), 'drive.dcparamsbak'),
                'file': (io.BytesIO(b'PK\x03\x04'), 'proiect.zip')}
        return self.client.post(cale, data=date, content_type='multipart/form-data', **extra)

    def test_dau_404_fara_sesiune_cu_sesiune_si_cu_token(self):
        for cale in self.RUTE:
            with self.subTest(cale=cale, cine='anonim'):
                r = self.upload(cale)
                self.assertEqual(r.status_code, 404)
                self.assertEqual(r.get_json(), {'error': 'Endpoint inexistent'})
        for cine, antete in (('masina', self.bearer()), ('dispozitiv', self.bearer(DEVICE))):
            for cale in self.RUTE:
                with self.subTest(cale=cale, cine=cine):
                    self.assertEqual(self.upload(cale, headers=antete).status_code, 404)
        self.assertEqual(self.login().status_code, 200)
        for cale in self.RUTE:
            with self.subTest(cale=cale, cine='sesiune'):
                self.client.get('/api/stats')                 # cookie-ul csrf apare pe un raspuns autentificat
                token = self.client.get_cookie('csrf_token').value
                self.assertEqual(self.upload(cale, headers={'X-CSRF-Token': token}).status_code, 404)

    def test_nu_mai_exista_nicio_regula_pe_ele(self):
        reguli = [r.rule for r in self.app_module.app.url_map.iter_rules()]
        for cale in self.RUTE:
            self.assertNotIn(cale, reguli)
        self.assertEqual([r for r in reguli if 'import-abb' in r or 'import-archive' in r], [])

    def test_parserele_de_parametri_au_plecat_odata_cu_ele(self):
        self.assertFalse(os.path.exists(os.path.join(RADACINA, 'scripts', 'parse_params')))
        import blueprints.projects as projects
        for ramas in ('parse_archive', 'parse_abb', 'abb_drive_info', '_filter_drive_params'):
            self.assertFalse(hasattr(projects, ramas), ramas)

    # Gardianul clasei: o ruta de API care raspunde fara nicio credentiala a fost exact aici
    # (doua, ramase de la calculatorul public). Singurele publice sunt sanatatea serverului.
    PUBLICE = {'/api/healthz'}

    def test_nicio_alta_ruta_de_api_nu_raspunde_anonim(self):
        import re
        # O cerere pe (ruta, metoda), toate de la acelasi IP: la 61 de perechi limita de 60/minut
        # raspundea 429 in locul lui 401 (garda nu masoara limita).
        self.patch(self.app_module, 'RATE_LIMIT', 100000)
        verificate = 0
        for regula in self.app_module.app.url_map.iter_rules():
            if not regula.rule.startswith('/api/') or regula.rule in self.PUBLICE:
                continue
            cale = re.sub(r'<[^>]+>', 'x', regula.rule)
            for metoda in sorted(regula.methods - {'HEAD', 'OPTIONS'}):
                with self.subTest(metoda=metoda, cale=regula.rule):
                    r = self.client.open(cale, method=metoda, json={})
                    self.assertEqual(r.status_code, 401, 'raspunde fara login')
                    verificate += 1
        self.assertGreater(verificate, 30, 'garda trebuie sa vada rutele aplicatiei, nu o lista goala')


class RuteleFaraApelantScoaseDupaRetragere(CuAplicatia):
    """Rutele pe care nu le mai chema nimic (nici Torqa, nici uneltele din vault, nici un pas de
    skill) au plecat pe 2026-10-03, la curatenia de dupa retragere: lista de clienti, agenda
    „Astazi" si pickerul ei, cautarea globala si exportul PDF. Torqa isi face Today singur, din
    `/api/sync/snapshot` (`viu`), iar cautarea si PDF-ul n-au ajuns in el."""

    RUTE = (
        ('get', '/api/clienti'), ('post', '/api/clienti'),
        ('get', '/api/clienti/c1'), ('put', '/api/clienti/c1'), ('delete', '/api/clienti/c1'),
        ('get', '/api/agenda/today'), ('get', '/api/agenda/candidates'), ('post', '/api/agenda/reorder'),
        ('get', '/api/search'), ('get', '/api/export/pdf'),
        # A doua curatenie, tot pe 2026-10-03 (inventarul functiilor, alegerea lui Ion): importul
        # de debrief, deploy-ul cu token si redirectul vechi de sanatate.
        ('post', '/api/import/debrief'), ('post', '/api/deploy'), ('get', '/api/health'),
        # 2026-12-06: aliasul Obsidian al lui `/api/vault/note` (Torqa citeste prin `/api/vault/note`), cu orice verb.
        ('get', '/api/obsidian/note'), ('put', '/api/obsidian/note'), ('post', '/api/obsidian/note'),
        ('delete', '/api/obsidian/note'), ('patch', '/api/obsidian/note'),
    )
    # Ce ramane viu din vecinatatea lor: le tine un apelant (Cowork, un skill, Torqa, un script).
    RAMASE = ('/api/stats', '/api/obsidian/vault-key', '/api/obsidian/vault-sync', '/api/vault/note',
              '/api/healthz', '/api/sync/snapshot', '/api/calendar', '/api/proiecte/<project_id>/snapshot',
              '/api/backup', '/api/restore')

    def test_rutele_dau_404_si_cu_token_de_masina(self):
        # Cu Bearer, ca o POST/PUT/DELETE cu sesiune dar fara antet CSRF sa nu fie oprita de 403
        # inainte sa se afle ca ruta nu exista.
        for metoda, cale in self.RUTE:
            with self.subTest(metoda=metoda, cale=cale):
                r = getattr(self.client, metoda)(cale, json={}, headers=self.bearer())
                self.assertEqual(r.status_code, 404)
                self.assertEqual(r.get_json(), {'error': 'Endpoint inexistent'})

    def test_nu_mai_exista_nicio_regula_pe_prefixele_plecate(self):
        reguli = [r.rule for r in self.app_module.app.url_map.iter_rules()]
        for prefix in ('/api/clienti', '/api/agenda', '/api/search', '/api/export'):
            self.assertEqual([r for r in reguli if r.startswith(prefix)], [], prefix)

    def test_ce_trebuia_sa_ramana_a_ramas(self):
        reguli = {r.rule for r in self.app_module.app.url_map.iter_rules()}
        for cale in self.RAMASE:
            self.assertIn(cale, reguli, cale)
        self.assertEqual(self.client.get('/api/stats', headers=self.bearer()).status_code, 200)
        self.assertEqual(self.client.get('/api/healthz').status_code, 200)

    def test_nota_din_vault_nu_se_mai_scrie_ca_pe_vremea_obsidian(self):
        # `PUT /api/obsidian/note` a plecat pe 2026-10-03 si ruta intreaga pe 2026-12-06 (404). `PUT /api/vault/note` a venit pe 2026-12-07
        # (editarea unei note din Torqa, `test_vault_scriere.py`): vechiul corp {path, content}, fara `base`, nu mai scrie nimic (400).
        r = self.client.put('/api/obsidian/note', json={'path': 'a.md', 'content': 'x'}, headers=self.bearer())
        self.assertEqual(r.status_code, 404)
        r = self.client.put('/api/vault/note', json={'path': 'a.md', 'content': 'x'}, headers=self.bearer())
        self.assertEqual(r.status_code, 400)

    def test_snapshotul_proiectului_fara_client_si_calcule(self):
        # `clienti` si `calcule` au plecat in v43; snapshotul (pasul 0A al debrief-ului) da
        # proiectul, cu clientul ca text, si taskurile.
        r = self.client.post('/api/proiecte', headers=self.bearer(),
                             json={'id': 'p-snap', 'tip': 'PIF', 'nume': 'Pompa', 'client': 'ACME'})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        snap = self.client.get('/api/proiecte/p-snap/snapshot', headers=self.bearer()).get_json()
        self.assertEqual(set(snap), {'meta', 'proiect', 'tasks'})
        self.assertEqual(snap['proiect']['client'], 'ACME')
        import database
        conn = database.get_db()
        tabele = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        conn.close()
        self.assertFalse(tabele & {'clienti', 'calcule', 'task_dependencies'})
