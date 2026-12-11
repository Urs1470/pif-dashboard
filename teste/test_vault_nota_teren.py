"""Nota de teren din Torqa: `POST /api/vault/nota-teren` (`blueprints/vault.py`), inserarea (`blueprints/vault_nota_teren.py`) si `nota_teren` pe `GET /api/vault/note`.

Pazite aici, toate tacute daca se strica:
  - inserarea da acelasi text, la octet, ca `pifVaultFieldNoteInsert` din Torqa: cazurile din spec-ul lui (`pif-vault-knowledge-docs.util.spec.ts`) sunt repetate
    mai jos, in aceeasi ordine; mai sus de ele, 4000 de cazuri generate au fost comparate cu functia TS rulata in node (cu zero diferente; proba nu e in repo);
  - o retrimitere (aceeasi zi, acelasi minut, acelasi text) da 201 cu `exista: true` si nu face commit; alt minut sau alta zi se adauga;
  - sesiunea (cu CSRF), tokenul de masina si cel de dispozitiv scriu: 201 `{path, rev}`, un commit „Field note in <slug>” doar cu `notes.md`, oglinda curata;
  - calea e exact `wiki/job/projects/<client>/<slug>/notes.md`, exista deja, nu e legatura simbolica, nu se declara generata, iar dispozitivul nu ajunge la una exclusa;
  - textul 1-4000 de caractere dupa taiere, fara NUL; ziua `DD.MM.YYYY`, ora `HH:MM`; chei necunoscute, tipuri gresite, corp mare: 400/413 fara nicio comanda git;
  - dispozitivul tot nu salveaza note (`PUT /api/vault/note` 401), nu are alta scriere noua sub `/api/vault/` si nu foloseste ruta cu alt verb;
  - 60 pe ora pe identitate (un cos pentru fiecare), doar cererile valide se numara; 429 cu `Retry-After`;
  - o adaugare nu da 409: un alt scriitor care a impins intre timp (inainte de cerere sau intre fetch si push) are textul pastrat, iar linia noua vine peste el;
  - esecuri git: 503, oglinda curata, nimic scris; textul notei nu ajunge in log.
Date inventate (`client-exemplu`, `proiect-exemplu`). Git e real (remote bare + oglinda superficiala, in directoare temporare).
"""

import logging
import os
import subprocess
import unittest

from _aplicatia import DEVICE, FULL
from blueprints import obsidian, vault, vault_nota_teren
from blueprints.vault_nota_teren import insereaza
from test_vault_scriere import CuOglindaGit, NOTA, ORIGINAL_GIT, g, sha

PROIECT = 'wiki/job/projects/client-exemplu/proiect-exemplu/'
NOTES = PROIECT + 'notes.md'
NOTES_CRLF = 'wiki/job/projects/client-exemplu/proiect-crlf/notes.md'
NOTES_GEN = 'wiki/job/projects/client-exemplu/proiect-generat/notes.md'
NOTES_LEG = 'wiki/job/projects/client-exemplu/proiect-legatura/notes.md'
NOTES_MARE = 'wiki/job/projects/client-exemplu/proiect-mare/notes.md'
NOTES_SECRET = 'wiki/job/projects/client-secret/proiect-secret/notes.md'
NOTES_LIPSA = 'wiki/job/projects/client-exemplu/proiect-gol/notes.md'
README = PROIECT + 'README.md'

CONTINUT = ('# Note de teren — Proiect Exemplu\n\n## [10.12.2026]\n\nvechi\n').encode()
ZI, ORA = '11.12.2026', '14:05'
MARCAJ = 'ZZ-text-secret-de-nota-ZZ'


class CuProiecte(CuOglindaGit):
    """Oglinda din `CuOglindaGit`, plus dosarele de proiect cu `notes.md` de care au nevoie testele (impinse prin `alt`)."""

    def setUp(self):
        super().setUp()
        vault.limita_nota_teren.goleste()
        self.addCleanup(vault.limita_nota_teren.goleste)
        proiecte = {
            NOTES: CONTINUT,
            NOTES_CRLF: b'# Note\r\n\r\n## [11.12.2026]\r\n\r\nvechi\r\n',
            NOTES_GEN: b'# Note\n\n> Generat de tools/x.py; nu se editeaza de mana.\n',
            NOTES_MARE: b'# Mare\n' + b'x' * (1024 * 1024 - 20) + b'\n',
            NOTES_SECRET: CONTINUT,
            'wiki/job/projects/client-exemplu/proiect-legatura/README.md': b'# Legatura\n',
            'references/vault-exclude.txt': b'wiki/personal/\nwiki/job/projects/client-secret/\n',
        }
        for rel, c in proiecte.items():
            cale = os.path.join(self.alt, *rel.split('/'))
            os.makedirs(os.path.dirname(cale), exist_ok=True)
            with open(cale, 'wb') as fh:
                fh.write(c)
            g(self.alt, 'add', '--', rel)
        os.symlink('../proiect-exemplu/notes.md', os.path.join(self.alt, *NOTES_LEG.split('/')))
        g(self.alt, 'add', '--', NOTES_LEG)
        g(self.alt, 'commit', '-q', '-m', 'proiecte')
        g(self.alt, 'push', '-q', 'origin', 'main')
        g(self.vault, 'fetch', '-q', 'origin', 'main')
        g(self.vault, 'reset', '-q', '--hard', 'origin/main')
        from test_vault_cititor import reseteaza_lista
        reseteaza_lista()

    # ---- ajutoare

    def corp(self, **schimbari):
        corp = {'path': NOTES, 'text': 'Letoff blocat', 'day': ZI, 'time': ORA}
        corp.update(schimbari)
        return {k: v for k, v in corp.items() if v is not None}

    def post(self, corp=None, token=FULL, **schimbari):
        corp = self.corp(**schimbari) if corp is None else corp
        return self.client.post('/api/vault/nota-teren', json=corp, headers=self.bearer(token) if token else {})

    def post_brut(self, date, token=FULL):
        return self.client.post('/api/vault/nota-teren', data=date, content_type='application/json', headers=self.bearer(token))

    def asteptat(self, c=CONTINUT, text='Letoff blocat'):
        return insereaza(c.decode(), ZI, ORA, text).encode()

    def fara_efect(self, r, status, cod, rel=NOTES):
        self.assertEqual((r.status_code, r.get_json().get('code')), (status, cod), r.get_data(as_text=True))
        self.assertEqual(self.comenzi, [], 'nicio comanda git')
        self.assertEqual(self.citeste_disc(rel), self.remote_continut(rel))


class AdaugareReusita(CuProiecte):

    def verifica_201(self, r, rel=NOTES, inainte=CONTINUT, text='Letoff blocat'):
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        nou = self.asteptat(inainte, text)
        j = r.get_json()
        self.assertEqual(j, {'path': rel, 'rev': sha(nou)})
        self.assertEqual(self.remote_continut(rel), nou)
        self.assertEqual(self.citeste_disc(rel), nou)
        slug = rel.split('/')[-2]
        self.assertEqual(self.remote('log', '-1', '--format=%an|%s', 'main'), 'PIF Dashboard|Field note in ' + slug)
        self.assertEqual(self.remote('show', '--name-only', '--format=', 'main'), rel)
        self.asteapta_curat()
        self.assertEqual(g(self.vault, 'rev-parse', '--is-shallow-repository'), 'true', 'oglinda ramane superficiala')

    def test_tokenul_de_masina(self):
        self.verifica_201(self.post(token=FULL))

    def test_tokenul_de_dispozitiv(self):
        self.verifica_201(self.post(token=DEVICE))

    def test_sesiunea_cu_csrf(self):
        self.assertEqual(self.login().status_code, 200)
        csrf = {'X-CSRF-Token': self.client.get_cookie('csrf_token').value}
        r = self.client.post('/api/vault/nota-teren', json=self.corp(), headers=csrf)
        self.verifica_201(r)

    def test_sesiunea_fara_csrf_nu_scrie(self):
        self.assertEqual(self.login().status_code, 200)
        r = self.client.post('/api/vault/nota-teren', json=self.corp())
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.citeste_disc(NOTES), CONTINUT)

    def test_fara_token_si_cu_token_gresit_401(self):
        for token in (None, 'nu-e-tokenul'):
            with self.subTest(token=token):
                self.assertEqual(self.post(token=token).status_code, 401)
        self.assertEqual(self.citeste_disc(NOTES), CONTINUT)

    def test_crlf_ramane_crlf(self):
        n = b'# Note\r\n\r\n## [11.12.2026]\r\n\r\nvechi\r\n'
        r = self.post(path=NOTES_CRLF)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual(self.citeste_disc(NOTES_CRLF), n + b'\r\n**14:05** Letoff blocat\r\n')

    def test_textul_se_taie_si_ajunge_pe_un_rand(self):
        r = self.post(text='  a\r\nb\n\nc  ')
        self.assertEqual(r.status_code, 201)
        self.assertTrue(self.citeste_disc(NOTES).endswith(b'## [11.12.2026]\n\n**14:05** a b c\n'))

    def test_a_doua_cerere_identica_nu_face_commit_si_spune_exista(self):
        """Clientul retrimite dupa un raspuns pierdut: aceeasi zi, acelasi minut, acelasi text nu se scrie a doua oara."""
        r1 = self.post()
        self.assertEqual(r1.status_code, 201)
        self.assertNotIn('exista', r1.get_json())
        n, cap = self.comituri_remote(), self.remote('rev-parse', 'main')
        for token in (FULL, DEVICE):
            with self.subTest(token=token):
                r2 = self.post(token=token)
                self.assertEqual(r2.status_code, 201, r2.get_data(as_text=True))
                self.assertEqual(r2.get_json(), {'path': NOTES, 'rev': r1.get_json()['rev'], 'exista': True})
        self.assertEqual(self.comituri_remote(), n, 'niciun commit nou')
        self.assertEqual(self.remote('rev-parse', 'main'), cap)
        self.assertEqual(self.citeste_disc(NOTES), self.asteptat())
        self.asteapta_curat()

    def test_a_doua_cerere_cu_acelasi_text_pe_mai_multe_randuri_e_tot_o_retrimitere(self):
        self.assertEqual(self.post(text='a\nb').status_code, 201)
        r = self.post(text=' a\r\nb ')
        self.assertEqual((r.status_code, r.get_json().get('exista')), (201, True))
        self.assertEqual(self.citeste_disc(NOTES).count(b'**14:05** a b'), 1)

    def test_acelasi_text_la_alt_minut_se_adauga(self):
        self.assertEqual(self.post().status_code, 201)
        n = self.comituri_remote()
        r = self.post(time='14:06')
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertNotIn('exista', r.get_json())
        self.assertEqual(self.comituri_remote(), n + 1)
        self.assertTrue(self.citeste_disc(NOTES).endswith(b'**14:05** Letoff blocat\n\n**14:06** Letoff blocat\n'))

    def test_acelasi_text_in_alta_zi_se_adauga(self):
        self.assertEqual(self.post().status_code, 201)
        n = self.comituri_remote()
        r = self.post(day='12.12.2026')
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertNotIn('exista', r.get_json())
        self.assertEqual(self.comituri_remote(), n + 1)
        self.assertTrue(self.citeste_disc(NOTES).endswith(b'## [11.12.2026]\n\n**14:05** Letoff blocat\n\n## [12.12.2026]\n\n**14:05** Letoff blocat\n'))

    def test_aceeasi_linie_sub_alta_zi_nu_conteaza(self):
        """Linia exista, dar sub alt antet: ziua ceruta nu o are, deci se adauga."""
        c = CONTINUT + b'\n## [11.12.2026]\n\n**14:05** Letoff blocat\n\n## [12.12.2026]\n\nvechi\n'
        self.alt_scrie(NOTES, c)
        r = self.post(day='12.12.2026')
        self.assertEqual((r.status_code, r.get_json().get('exista')), (201, None))
        self.assertTrue(self.citeste_disc(NOTES).endswith(b'vechi\n\n**14:05** Letoff blocat\n'))

    def test_retrimiterea_dupa_ce_alt_scriitor_a_impins_linia_nu_dubleaza(self):
        """Raspunsul s-a pierdut dupa ce linia a ajuns in remote, iar oglinda inca nu o stie: fetch-ul din cerere o vede."""
        self.alt_scrie(NOTES, self.asteptat())
        n = self.comituri_remote()
        r = self.post()
        self.assertEqual((r.status_code, r.get_json().get('exista')), (201, True))
        self.assertEqual(self.comituri_remote(), n)
        self.assertEqual(self.citeste_disc(NOTES), self.asteptat())
        self.asteapta_curat()

    def test_un_alt_scriitor_care_a_impins_inainte_nu_da_conflict(self):
        self.alt_scrie(NOTES, CONTINUT + b'\n## [11.12.2026]\n\ndin alta parte\n')
        r = self.post()
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual(self.remote_continut(NOTES), self.asteptat(CONTINUT + b'\n## [11.12.2026]\n\ndin alta parte\n'))
        self.asteapta_curat()

    def test_push_respins_apoi_linia_vine_peste_ce_a_impins_celalalt(self):
        altul = CONTINUT + b'\n## [11.12.2026]\n\nimpins intre fetch si push\n'

        def concurent(nr):
            if nr == 1:
                self.alt_scrie(NOTES, altul)

        impinse = self.urmareste_git(concurent)
        r = self.post()
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual(len(impinse), 2, 'un push respins si unul reusit')
        self.assertEqual(self.remote_continut(NOTES), self.asteptat(altul))
        self.assertEqual(r.get_json()['rev'], sha(self.asteptat(altul)))
        self.asteapta_curat()


class CaiRefuzate(CuProiecte):

    def setUp(self):
        super().setUp()
        self.urmareste_git()

    def test_alta_nota_decat_notes_md_al_unui_proiect(self):
        for rel in (NOTA, README, PROIECT + 'derivate/notes.md', PROIECT + 'notes.md.bak', PROIECT + 'Notes.md', PROIECT + 'NOTES.MD',
                    'wiki/job/projects/client-exemplu/notes.md', 'wiki/job/projects/notes.md', 'wiki/job/projects/a/b/c/notes.md',
                    'wiki/personal/proiect-exemplu/notes.md', 'notes/projects/c/s/notes.md', 'references/privat.md', 'tools/x.md', 'notes.md', 'x'):
            for token in (FULL, DEVICE):
                with self.subTest(rel=rel, token=token):
                    self.fara_efect(self.post(path=rel, token=token), 400, 'cale_invalida', NOTA)

    def test_componente_cu_puncte_si_cai_absolute(self):
        for rel in ('wiki/job/projects/client-exemplu/../client-exemplu/proiect-exemplu/notes.md', '../' + NOTES, NOTES + '/..',
                    'wiki/job/projects/client-exemplu/proiect-exemplu/./notes.md', 'wiki\\job\\projects\\..\\projects\\client-exemplu\\proiect-exemplu\\notes.md'):
            with self.subTest(rel=rel):
                self.fara_efect(self.post(path=rel), 400, 'cale_invalida', NOTA)
        for rel, cod in (('/' + NOTES, 400), ('C:/' + NOTES, 400), ('wiki/job/projects/.ascuns/x/notes.md', 403), ('wiki/job/projects/c/.x/notes.md', 403)):
            with self.subTest(rel=rel):
                r = self.post(path=rel)
                self.fara_efect(r, cod, 'cale_invalida' if cod == 400 else 'cale_refuzata', NOTA)

    def test_cale_cu_caracter_de_control(self):
        self.fara_efect(self.post(path=NOTES + '\x00'), 400, 'nul', NOTA)
        self.fara_efect(self.post(path=NOTES.replace('proiect-exemplu', 'proiect\n')), 400, 'cale_invalida', NOTA)

    def test_nota_care_nu_exista_nu_se_creeaza(self):
        for token in (FULL, DEVICE):
            with self.subTest(token=token):
                r = self.post(path=NOTES_LIPSA, token=token)
                self.assertEqual((r.status_code, r.get_json()['code']), (404, 'nu_exista'))
                self.assertEqual(self.comenzi, [])
                self.assertFalse(os.path.exists(os.path.join(self.vault, *NOTES_LIPSA.split('/'))))

    def test_nota_exclusa_pentru_dispozitiv(self):
        r = self.post(path=NOTES_SECRET, token=DEVICE)
        self.assertEqual((r.status_code, r.get_json()['code']), (403, 'exclus'))
        self.assertEqual(self.comenzi, [])
        self.assertEqual(self.citeste_disc(NOTES_SECRET), CONTINUT)
        # 403 si 404 nu arata dispozitivului ce exista: un proiect exclus care nu are `notes.md` da tot 403
        lipsa = NOTES_SECRET.replace('proiect-secret', 'alt-proiect')
        self.assertEqual(self.post(path=lipsa, token=DEVICE).get_json()['code'], 'exclus')

    def test_nota_exclusa_pentru_dispozitiv_o_scriu_masina_si_sesiunea(self):
        """Lista de excluderi e a dispozitivului; masina si sesiunea vad tot, ca la citire."""
        self.assertEqual(self.post(path=NOTES_SECRET, token=FULL).status_code, 201)

    def test_legatura_simbolica_si_nota_generata(self):
        for rel in (NOTES_LEG, NOTES_GEN):
            for token in (FULL, DEVICE):
                with self.subTest(rel=rel, token=token):
                    r = self.post(path=rel, token=token)
                    self.assertEqual((r.status_code, r.get_json()['code']), (403, 'nu_se_salveaza'))
        self.assertEqual(self.comenzi, [])

    def test_nota_de_un_mebibyte_nu_trece_de_limita(self):
        r = self.post(path=NOTES_MARE, text='x' * 100)
        self.assertEqual((r.status_code, r.get_json()['code']), (413, 'nota_prea_mare'))
        self.assertEqual(self.citeste_disc(NOTES_MARE), self.remote_continut(NOTES_MARE))
        self.asteapta_curat()


class TextZiOra(CuProiecte):

    def setUp(self):
        super().setUp()
        self.urmareste_git()

    def refuz(self, cod, status=400, **schimbari):
        self.fara_efect(self.post(**schimbari), status, cod)

    def test_limitele_textului(self):
        self.refuz('text_gol', text='')
        self.refuz('text_gol', text=' \n\t\u00a0\ufeff ')
        self.refuz('text_lung', text='x' * 4001)
        self.refuz('text_lung', text=' ' * 10 + 'x' * 4001 + ' ')
        self.refuz('nul', text='a\x00b')
        self.refuz('text_invalid', text='a\ud800b')

    def test_textul_de_la_o_la_patru_mii_de_caractere_trece(self):
        for text in ('x', ' ' * 50 + 'x' * 4000 + '\n  ', 'ă' * 4000, '😀' * 4000, 'z' * 3999 + '\r\n'):
            with self.subTest(lungime=len(text)):
                r = self.post(text=text)
                self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertIn(('**14:05** ' + '😀' * 4000 + '\n').encode(), self.citeste_disc(NOTES))

    def test_campuri_gresite(self):
        self.refuz('camp_invalid', text=5)
        self.refuz('camp_invalid', day=None)
        self.refuz('camp_invalid', time=None)
        self.refuz('camp_invalid', path=None)
        self.refuz('camp_invalid', path=['x'])
        self.refuz('camp_necunoscut', base='0' * 64)
        self.refuz('camp_necunoscut', content='x')
        self.refuz('camp_necunoscut', rev='x')

    def test_ziua(self):
        for zi in ('31.02.2026', '00.12.2026', '32.12.2026', '11.13.2026', '11.00.2026', '2026-12-11', '1.1.2026', '11.12.26', '11.12.2026 ', ' 11.12.2026',
                   '11/12/2026', '١١.١٢.٢٠٢٦', '11.12.0999', '11.12.3000', '29.02.2027', '', '11.12.2026\n'):
            with self.subTest(zi=zi):
                self.refuz('zi_invalida', day=zi)
        self.assertEqual(self.post(day='29.02.2028').status_code, 201, 'an bisect')

    def test_ora(self):
        for ora in ('24:00', '9:05', '14:5', '14.05', '14:05:00', '1405', '', ' 14:05', '14:60', '99:99', '14:05\n', '١٤:٠٥'):
            with self.subTest(ora=ora):
                self.refuz('ora_invalida', time=ora)
        for ora in ('00:00', '23:59'):
            self.comenzi.clear()
            self.assertEqual(self.post(time=ora).status_code, 201, ora)

    def test_corpul(self):
        for brut in (b'', b'nu e json', b'[]', b'"x"', b'null', b'5', b'\xff\xfe', b'{"path": '):
            with self.subTest(brut=brut):
                self.fara_efect(self.post_brut(brut), 400, 'corp_invalid')
        r = self.post_brut(b'{"text": "' + b'x' * (64 * 1024) + b'"}')
        self.fara_efect(r, 413, 'corp_prea_mare')


class ModelulDeLimita(CuProiecte):

    def test_constantele_sunt_60_pe_ora(self):
        self.assertEqual((vault.limita_nota_teren.limita, vault.limita_nota_teren.fereastra), (60, 3600))

    def test_a_patra_cerere_da_429_si_fiecare_identitate_are_cosul_ei(self):
        self.patch(vault, 'limita_nota_teren', vault._LimitaNotaTeren(3, 3600, cale=os.path.join(self.dir_temp(), 'limita.db')))
        self.patch(self.app_module, 'RATE_LIMIT', 100000)
        self.assertEqual([self.post(text='n%d' % i, token=DEVICE).status_code for i in range(3)], [201, 201, 201])
        self.comenzi.clear()
        self.urmareste_git()
        n = self.comituri_remote()
        r = self.post(token=DEVICE)
        self.assertEqual((r.status_code, r.get_json()['code']), (429, 'prea_multe'), r.get_data(as_text=True))
        self.assertEqual(r.headers['Retry-After'], '3600')
        self.assertEqual(self.comenzi, [], 'a patra nu ajunge la git')
        self.assertEqual(self.comituri_remote(), n)
        self.assertEqual(self.post(token=FULL).status_code, 201, 'masina are cosul ei')
        self.assertEqual(self.login().status_code, 200)
        csrf = {'X-CSRF-Token': self.client.get_cookie('csrf_token').value}
        self.assertEqual(self.client.post('/api/vault/nota-teren', json=self.corp(), headers=csrf).status_code, 201, 'sesiunea are cosul ei')

    def test_cererile_gresite_nu_se_numara(self):
        self.patch(vault, 'limita_nota_teren', vault._LimitaNotaTeren(2, 3600, cale=os.path.join(self.dir_temp(), 'limita.db')))
        for _ in range(5):
            self.assertEqual(self.post(token=DEVICE, text='').status_code, 400)
            self.assertEqual(self.post(token=DEVICE, path=NOTES_LIPSA).status_code, 404)
            self.assertEqual(self.post(token=DEVICE, path=NOTES_SECRET).status_code, 403)
        self.assertEqual([self.post(token=DEVICE).status_code for _ in range(3)], [201, 201, 429])

    def test_fisierul_limitei_nu_e_al_loginului(self):
        """Limita de login sterge intrarile mai vechi de 5 minute din fisierul ei; a notei sta in alt fisier."""
        self.assertTrue(vault.limita_nota_teren.cale.endswith('.ratelimit.nota-teren'))
        self.assertNotEqual(vault.limita_nota_teren.cale, self.app_module.login_limit.cale)


class DispozitivulTotNuSalveazaNote(CuProiecte):

    def test_regula_pe_verbe(self):
        from utils import device_token_denied
        for metoda, cale, refuzat in (
            ('POST', '/api/vault/nota-teren', False), ('PUT', '/api/vault/nota-teren', True), ('PATCH', '/api/vault/nota-teren', True),
            ('DELETE', '/api/vault/nota-teren', True), ('GET', '/api/vault/nota-teren', False),
            ('PUT', '/api/vault/recent', False), ('POST', '/api/vault/recent', True),
            ('PUT', '/api/vault/note', True), ('POST', '/api/vault/note', True), ('POST', '/api/vault/nota-teren/x', True),
            ('POST', '/api/vault/nota-teren/', True), ('POST', '/api/vault/alta', True),
        ):
            with self.subTest(metoda=metoda, cale=cale):
                self.assertEqual(device_token_denied(metoda, cale), refuzat)

    def test_put_note_ramane_401_pentru_dispozitiv(self):
        self.urmareste_git()
        r = self.put(NOTES, 'furat\n', sha(CONTINUT), token=DEVICE)
        self.assertEqual(r.status_code, 401)
        self.assertEqual(self.comenzi, [])
        self.assertEqual(self.citeste_disc(NOTES), CONTINUT)

    def test_get_cu_dispozitivul_nu_e_ruta_de_citire(self):
        r = self.client.get('/api/vault/nota-teren', headers=self.bearer(DEVICE))
        self.assertEqual(r.status_code, 405)

    def test_dispozitivul_nu_scrie_note_sub_alta_ruta_vault(self):
        for cale in ('/api/vault/nota-teren/x', '/api/vault/tree', '/api/vault/note'):
            with self.subTest(cale=cale):
                r = self.client.post(cale, json=self.corp(), headers=self.bearer(DEVICE))
                self.assertIn(r.status_code, (401, 404, 405))


class SemnalulNotaTeren(CuProiecte):
    """`nota_teren` pe `GET /api/vault/note`: doar pe `notes.md` de proiect, cat timp ruta ar primi calea."""

    def get_j(self, rel, token=FULL):
        r = self.get(rel, token=token)
        self.assertEqual(r.status_code, 200, rel)
        return r.get_json()

    def test_true_pe_notes_md_si_pentru_dispozitiv_cu_editable_false(self):
        self.assertIs(self.get_j(NOTES)['nota_teren'], True)
        j = self.get_j(NOTES, token=DEVICE)
        self.assertIs(j['nota_teren'], True)
        self.assertIs(j['editable'], False)
        self.assertIs(self.get_j(NOTES_CRLF)['nota_teren'], True)

    def test_false_cand_nota_nu_se_poate_salva(self):
        self.assertIs(self.get_j(NOTES_GEN)['nota_teren'], False)
        self.assertIs(self.get_j(NOTES_LEG)['nota_teren'], False, 'legatura simbolica: calea reala nu e un notes.md de proiect')

    def test_lipseste_pe_orice_alta_nota(self):
        for rel in (NOTA, README, 'notes/atomic/idee.md'):
            with self.subTest(rel=rel):
                self.assertNotIn('nota_teren', self.get_j(rel))

    def test_nota_exclusa_ramane_403_pentru_dispozitiv(self):
        self.assertEqual(self.get(NOTES_SECRET, token=DEVICE).status_code, 403)

    def test_restul_raspunsului_ramane_la_fel(self):
        j = self.get_j(NOTA)
        self.assertEqual(set(j), {'path', 'title', 'content', 'mtime', 'rev', 'editable'})


class EsecuriGitSiLog(CuProiecte):

    def inlocuieste(self, cand, ridica=None, rezultat=None):
        def fals(args, cwd=None, timeout=90):
            self.comenzi.append((list(args), timeout))
            if cand(args):
                if ridica is not None:
                    raise ridica
                return rezultat
            return ORIGINAL_GIT(args, cwd=cwd, timeout=timeout)
        self.patch(obsidian, '_git', fals)

    def verifica_503(self, r, cod):
        self.assertEqual((r.status_code, r.get_json()['code']), (503, cod), r.get_data(as_text=True))
        self.assertEqual(self.citeste_disc(NOTES), CONTINUT)
        self.assertEqual(self.remote_continut(NOTES), CONTINUT)
        self.asteapta_curat()

    def test_timeout_la_fetch(self):
        self.inlocuieste(lambda a: 'fetch' in a, ridica=subprocess.TimeoutExpired('git', 8))
        self.verifica_503(self.post(), 'timeout')

    def test_timeout_la_push_curata_oglinda(self):
        n = self.comituri_remote()
        self.inlocuieste(lambda a: 'push' in a, ridica=subprocess.TimeoutExpired('git', 8))
        self.verifica_503(self.post(), 'timeout')
        self.assertEqual(self.comituri_remote(), n)
        self.assertEqual(g(self.vault, 'rev-list', '--count', 'HEAD'), g(self.vault, 'rev-list', '--count', 'origin/main'), 'comitul nepus nu a ramas')

    def test_remote_inaccesibil(self):
        g(self.vault, 'remote', 'set-url', 'origin', os.path.join(self.bare, 'nu-exista'))
        self.verifica_503(self.post(), 'git_esuat')

    def test_fara_git_in_oglinda(self):
        import shutil
        shutil.rmtree(os.path.join(self.vault, '.git'))
        r = self.post()
        self.assertEqual((r.status_code, r.get_json()['code']), (503, 'fara_git'))

    def test_vault_neconfigurat(self):
        from utils import set_app_setting
        self.patch(vault, '_obsidian_vault', lambda: None)
        r = self.post()
        self.assertEqual((r.status_code, r.get_json()['code']), (400, 'vault_neconfigurat'))
        set_app_setting('obsidian_vault_path', self.vault)

    def test_textul_notei_nu_ajunge_in_log(self):
        inregistrari = []

        class Captura(logging.Handler):
            def emit(self, record):
                inregistrari.append(record.getMessage() + ' ' + (record.exc_text or ''))

        h = Captura(level=logging.DEBUG)
        radacina = logging.getLogger()
        radacina.addHandler(h)
        nivel = radacina.level
        radacina.setLevel(logging.DEBUG)
        self.addCleanup(radacina.removeHandler, h)
        self.addCleanup(radacina.setLevel, nivel)
        self.assertEqual(self.post(text=MARCAJ).status_code, 201)
        self.assertEqual(self.post(text=MARCAJ + '\x00').status_code, 400)
        self.assertEqual(self.post(text=MARCAJ, path=NOTES_LIPSA).status_code, 404)
        self.assertEqual(self.post(text=MARCAJ, day='nu').status_code, 400)
        self.assertEqual(self.post(corp={'path': NOTES, 'text': MARCAJ, 'extra': 1, 'day': ZI, 'time': ORA}).status_code, 400)
        self.inlocuieste(lambda a: 'push' in a, rezultat=(1, '', 'fatal: nu merge'))
        self.assertEqual(self.post(text=MARCAJ + ' bis').status_code, 503, 'alt text: aceeasi linie ar fi fost o retrimitere, fara git')
        self.assertTrue(inregistrari, 'captura nu a prins nimic (proba n-ar dovedi nimic)')
        self.assertTrue(any('/api/vault/nota-teren' in i for i in inregistrari))
        self.assertEqual([i for i in inregistrari if MARCAJ in i], [])



# =============================================================== inserarea: cazurile din spec-ul lui Torqa (`pifVaultFieldNoteInsert`)

class InserareaCaInTorqa(unittest.TestCase):
    """Fiecare test e un `it(...)` din `pif-vault-knowledge-docs.util.spec.ts`, cu aceleasi date si aceleasi asteptari."""

    NOTA = '\n'.join([
        '# Note de teren', '', '## [10.12.2026]', '', 'Intro of the tenth.', '', '### Puncte', '', '- a', '', '## [11.12.2026]', '',
        'Intro of the eleventh.', '', '### Calendar', '', 'text', '',
    ])

    def test_ziua_ca_in_note(self):
        """`pifVaultFieldNoteDay('2026-12-11')` e `11.12.2026`: ziua pe care o trimite clientul, nu una pe care serverul o calculeaza."""
        self.assertTrue(vault_nota_teren.zi_valida('11.12.2026'))

    def test_sub_antetul_zilei_inainte_de_primul_sub_antet(self):
        out = insereaza(self.NOTA, '11.12.2026', '14:05', 'Letoff blocat')
        self.assertEqual(out.split('\n'), [
            '# Note de teren', '', '## [10.12.2026]', '', 'Intro of the tenth.', '', '### Puncte', '', '- a', '', '## [11.12.2026]', '',
            'Intro of the eleventh.', '', '**14:05** Letoff blocat', '', '### Calendar', '', 'text', '',
        ])

    def test_sub_un_antet_fara_nimic_dedesubt_la_sfarsitul_fisierului(self):
        self.assertEqual(insereaza('## [11.12.2026]\n', '11.12.2026', '09:00', 'x'), '## [11.12.2026]\n\n**09:00** x\n')

    def test_ziua_fara_antet_se_adauga_la_sfarsit(self):
        out = insereaza('# T\n\n## [10.12.2026]\n\nold\n', '11.12.2026', '09:00', 'x')
        self.assertEqual(out, '# T\n\n## [10.12.2026]\n\nold\n\n## [11.12.2026]\n\n**09:00** x\n')

    def test_pastreaza_sfarsiturile_de_linie_si_pune_textul_pe_un_rand(self):
        out = insereaza('## [11.12.2026]\r\n\r\nold\r\n', '11.12.2026', '09:00', 'a\nb')
        self.assertEqual(out, '## [11.12.2026]\r\n\r\nold\r\n\r\n**09:00** a b\r\n')

    def test_o_zi_care_doar_incepe_la_fel_nu_e_ziua(self):
        out = insereaza('## [11.12.20269]\n\nold\n', '11.12.2026', '09:00', 'x')
        self.assertTrue(out.endswith('## [11.12.2026]\n\n**09:00** x\n'))

    def test_ignora_un_antet_si_un_sub_antet_intr_un_gard_de_cod(self):
        text = '\n'.join(['# T', '', '```md', '## [11.12.2026]', '```', '', '## [11.12.2026]', '', 'real', '', '```', '### not a heading', '```',
                          'after the fence', '', '### Sub', ''])
        self.assertEqual(insereaza(text, '11.12.2026', '09:00', 'x').split('\n'), [
            '# T', '', '```md', '## [11.12.2026]', '```', '', '## [11.12.2026]', '', 'real', '', '```', '### not a heading', '```',
            'after the fence', '', '**09:00** x', '', '### Sub', '',
        ])

    def test_adauga_ziua_cand_singurul_antet_e_intr_un_gard(self):
        out = insereaza('# T\n\n```\n## [11.12.2026]\n```\n', '11.12.2026', '09:00', 'x')
        self.assertEqual(out, '# T\n\n```\n## [11.12.2026]\n```\n\n## [11.12.2026]\n\n**09:00** x\n')

    def test_ziua_se_termina_la_un_titlu_nou(self):
        out = insereaza('## [11.12.2026]\n\nold\n\n# Annex\n\ntext\n', '11.12.2026', '09:00', 'x')
        self.assertEqual(out, '## [11.12.2026]\n\nold\n\n**09:00** x\n\n# Annex\n\ntext\n')

    def test_antetul_in_forma_iso_e_aceeasi_zi_si_nu_se_adauga_altul(self):
        text = '# T\n\n## 2026-12-11 — dosar\n\nold\n\n## 2026-12-12\n\nnext\n'
        out = insereaza(text, '11.12.2026', '09:00', 'x')
        self.assertEqual(out, '# T\n\n## 2026-12-11 — dosar\n\nold\n\n**09:00** x\n\n## 2026-12-12\n\nnext\n')
        self.assertEqual([l for l in out.split('\n') if l.startswith('## ')], ['## 2026-12-11 — dosar', '## 2026-12-12'])

    def test_forma_iso_cu_paranteze_si_forma_cu_puncte_fara_paranteze(self):
        self.assertEqual(insereaza('## [2026-12-11]\n', '11.12.2026', '09:00', 'x'), '## [2026-12-11]\n\n**09:00** x\n')
        self.assertEqual(insereaza('## 11.12.2026 — site\n', '11.12.2026', '09:00', 'x'), '## 11.12.2026 — site\n\n**09:00** x\n')

    def test_o_alta_zi_iso_nu_e_ziua(self):
        out = insereaza('## 2026-12-110\n\nold\n', '11.12.2026', '09:00', 'x')
        self.assertTrue(out.endswith('## [11.12.2026]\n\n**09:00** x\n'))

    # ---- cazuri in plus: locurile unde Python si JS difera (vezi capul modulului), fixate ca asteptari scrise de mana

    def test_spatiile_sunt_cele_din_javascript(self):
        self.assertEqual(insereaza('## [11.12.2026]\n', '11.12.2026', '09:00', '\u00a0\ufeff x \u2003'), '## [11.12.2026]\n\n**09:00** x\n')
        # o linie cu doar U+00A0 sau U+FEFF e goala pentru `trim()` din JS; una cu U+0085 sau U+001C nu e
        self.assertEqual(insereaza('## [11.12.2026]\n\nold\n\u00a0\n\ufeff\n### S\n', '11.12.2026', '09:00', 'x'),
                         '## [11.12.2026]\n\nold\n\n**09:00** x\n\n### S\n')
        self.assertEqual(insereaza('## [11.12.2026]\n\nold\n\x85\n### S\n', '11.12.2026', '09:00', 'x'),
                         '## [11.12.2026]\n\nold\n\x85\n\n**09:00** x\n\n### S\n')

    def test_antetul_de_zi_cu_cod_de_linie_unicode_dupa_data_nu_e_antet(self):
        # `.` din JS nu prinde U+2028: textul de dupa data nu poate trece peste el
        out = insereaza('## 11.12.2026\u2028x\n', '11.12.2026', '09:00', 'y')
        self.assertTrue(out.endswith('\n\n## [11.12.2026]\n\n**09:00** y\n'))

    def test_un_cr_singur_din_text_devine_spatiu(self):
        self.assertEqual(insereaza('## [11.12.2026]\n', '11.12.2026', '09:00', 'a\rb'), '## [11.12.2026]\n\n**09:00** a b\n')

    def test_nota_goala(self):
        self.assertEqual(insereaza('', '11.12.2026', '09:00', 'x'), '\n\n## [11.12.2026]\n\n**09:00** x\n')


class ExistaDeja(unittest.TestCase):
    """`exista`: linia exacta, doar in sectiunea zilei si in afara gardurilor de cod."""

    def test_cazuri(self):
        e = '**09:00** x'
        for nume, continut, asteptat in (
            ('sub antetul zilei', '## [11.12.2026]\n\n%s\n' % e, True),
            ('dupa alte linii ale zilei', '## [11.12.2026]\n\nold\n\n%s\n\n### S\n' % e, True),
            ('antet ISO', '## 2026-12-11 — dosar\n\n%s\n' % e, True),
            ('CRLF', '## [11.12.2026]\r\n\r\n%s\r\n' % e, True),
            ('alta zi', '## [10.12.2026]\n\n%s\n\n## [11.12.2026]\n\nold\n' % e, False),
            ('dupa un sub-antet, nu mai e a zilei', '## [11.12.2026]\n\n### S\n\n%s\n' % e, False),
            ('in gard de cod', '## [11.12.2026]\n\n```\n%s\n```\n' % e, False),
            ('alt minut', '## [11.12.2026]\n\n**09:01** x\n', False),
            ('alt text', '## [11.12.2026]\n\n**09:00** xy\n', False),
            ('linia doar contine textul', '## [11.12.2026]\n\ncu %s in mijloc\n' % e, False),
            ('fara antet', '%s\n' % e, False),
            ('nota goala', '', False),
        ):
            with self.subTest(nume):
                self.assertIs(vault_nota_teren.exista(continut, '11.12.2026', '09:00', 'x'), asteptat)


class Validatori(unittest.TestCase):

    def test_calea(self):
        self.assertEqual(vault_nota_teren.cale_nota_teren(NOTES), ('client-exemplu', 'proiect-exemplu'))
        for rel in ('', None, 5, NOTES + '\n', 'x/' + NOTES, NOTES[:-1], 'wiki/job/projects//proiect-exemplu/notes.md'):
            self.assertIsNone(vault_nota_teren.cale_nota_teren(rel), rel)


if __name__ == '__main__':
    unittest.main()
