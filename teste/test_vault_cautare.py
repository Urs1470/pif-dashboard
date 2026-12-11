"""Cautarea unica a cititorului de vault (`GET /api/vault/find`, V-S): note, coduri si manuale intr-un singur raspuns, cu ordonare dupa proiect.

Pazite aici, toate tacute daca se strica:
  - forma fiecarui fel de rezultat (de ea depinde Torqa): `note`, `code` (cu numele si `entries` din tabel), `manual` (titlu, familie, editie, pagini);
  - proiectul cerut (calea README-ului, dosarul lui sau `dashboard_id`) aduce inaintea celorlalte notele din dosarul lui si din familiile lui, codurile si
    manualele familiilor lui; un proiect necunoscut nu strica cautarea (`project: null`);
  - manualele: doar PDF-uri din `raw/<familie>/`, fara dosarele de clienti si de mail; editia inlocuita vine dupa cea curenta; fara diacritice;
  - tokenul de dispozitiv nu vede nimic exclus (nota, tabel, manual, proiect), iar o cerere fara token da 401;
  - validarile (400) si esecul motorului (502, 504); `/api/vault/search` ramane cum era.
vaultq e simulat (`_ruleaza_script`); oglinda git si `raw/` sunt cele de proba din `test_vault_acasa`.
"""

import json
import unittest
from unittest import mock

from _aplicatia import DEVICE, FULL

from blueprints import vault
from test_vault_acasa import CuOglinda, FAULTS_S, FAULTS_X1, FAULTS_X2, PARAMS_X1, linie_din, scrie

X1 = 'wiki/job/demo-drive-x1/'
PROIECT = 'wiki/job/projects/acme/2026-pif-linie/README.md'
ID_PROIECT = '11111111-2222-3333-4444-555555555555'


def hit(zona, titlu, cale, linie, snippet='fragment'):
    return ' [%s] %s\n    %s:%d\n    %s\n\n' % (zona, titlu, cale, linie, snippet)


def vaultq(*hituri):
    return mock.patch.object(vault, '_ruleaza_script', return_value=(0, ''.join(hituri), ''))


class Cautare(CuOglinda):

    def setUp(self):
        super().setUp()
        # Manualele: o editie veche (inlocuita), una curenta, un document in alta familie, un dosar de client si un fisier care nu e PDF.
        manifest = [
            {'path': 'demo-drive-x1/manual-a.pdf', 'pages': 14, 'doc': 'DOC-A', 'rev': 'B', 'date': '2020-03-01', 'supersedes': ['demo-drive-x1/vechi_RevA.pdf']},
            {'path': 'demo-drive-x1/vechi_RevA.pdf', 'pages': 10, 'doc': 'DOC-A', 'rev': 'A', 'date': '2018-05'},
            {'path': 'demo-drive-x1/sub/Hardware_Manual_3AXD500_RevG.pdf', 'pages': 502, 'doc': '3AXD500', 'rev': 'G', 'date': 'nu-e-data'},
            {'path': 'demo-secret/s.pdf', 'pages': 2},
            {'path': 'clienti/plan-x1.pdf', 'pages': 1},
        ]
        scrie(self.vault, 'references/data/raw-manifest.jsonl', '\n'.join(json.dumps(r) for r in manifest) + '\n')
        for rel in ('demo-drive-x1/vechi_RevA.pdf', 'demo-drive-x1/sub/Hardware_Manual_3AXD500_RevG.pdf', 'clienti/plan-x1.pdf'):
            scrie(self.insync, rel, b'%PDF-1.4\n%%EOF\n')
        scrie(self.insync, 'demo-drive-x1/lista-x1.txt', 'nu e PDF\n')
        self.seteaza_oglinda(self.vault)

    def find(self, token=DEVICE, **params):
        params.setdefault('q', 'x1')
        return self.get('/api/vault/find', token=token, query_string=params)

    def lista(self, r):
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    # ---------------------------------------------------------------- forma

    def test_forma_celor_trei_feluri(self):
        linie_f = linie_din(FAULTS_X1, '| F07801 |')
        cu = vaultq(hit('job', 'Demo Drive X1 — Commissioning', X1 + 'commissioning.md', 3, 'Daca apare F07801'),
                    hit('job', 'demo-drive-x1 › Fault & Warning Codes › F07801', X1 + 'fault-codes.md', linie_f, '| F07801 | Drive: Motor overcurrent |'))
        with cu:
            d = self.lista(self.find(q='F07801', token=FULL))
        self.assertEqual(set(d), {'query', 'project', 'counts', 'results'})
        self.assertEqual((d['query'], d['project']), ('F07801', None))
        self.assertEqual(d['counts'], {'note': 1, 'code': 1, 'manual': 0})
        self.assertEqual(d['results'], [
            {'kind': 'code', 'path': X1 + 'fault-codes.md', 'line': linie_f, 'family': 'demo-drive-x1', 'family_title': 'Demo Drive X1',
             'doc': 'fault-codes', 'table': 'faults', 'code': 'F07801', 'name': 'Drive: Motor overcurrent', 'entries': 1,
             'edition': 'DEMO X1 List Manual 01/2020, DOC-123, FW 1.0 (abcd1234)', 'stale': False, 'in_project': False},
            {'kind': 'note', 'path': X1 + 'commissioning.md', 'line': 3, 'title': 'Demo Drive X1 — Commissioning', 'snippet': 'Daca apare F07801',
             'zone': 'job', 'family': 'demo-drive-x1', 'in_project': False}], 'codul inaintea notei cand nu e proiect')

    def test_un_cod_cu_doua_randuri_iese_o_data_cu_entries(self):
        # Siemens: F07900 are doua randuri alaturate; un tabel de parametri se citeste prin aceeasi cale.
        scrie(self.vault, 'wiki/job/demo-drive-x2/fault-codes.md', FAULTS_S)
        self.seteaza_oglinda(self.vault)
        l1, l2 = linie_din(FAULTS_S, '| F07900 |'), linie_din(FAULTS_S, '| F07900 |') + 1
        with vaultq(hit('job', 'x2 › Fault & Warning Codes › F07900', 'wiki/job/demo-drive-x2/fault-codes.md', l1),
                    hit('job', 'x2 › Fault & Warning Codes › F07900', 'wiki/job/demo-drive-x2/fault-codes.md', l2)):
            d = self.lista(self.find(q='F07900', kinds='code', token=FULL))
        self.assertEqual(len(d['results']), 1)
        r = d['results'][0]
        self.assertEqual((r['code'], r['entries'], r['line'], r['family']), ('F07900', 2, l1, 'demo-drive-x2'))

    def test_parametrii_si_cod_a_carui_linie_nu_mai_e_in_tabel(self):
        lp = linie_din(PARAMS_X1, '| p0640 |')
        with vaultq(hit('job', 'demo-drive-x1 › Parameters › p0640', X1 + 'parameters.md', lp),
                    hit('job', 'demo-drive-x1 › Fault & Warning Codes › F99999', X1 + 'fault-codes.md', 9999)):
            d = self.lista(self.find(q='p0640', kinds='code', token=FULL))
        p, f = d['results']
        self.assertEqual((p['table'], p['doc'], p['code'], p['name'], p['stale']), ('parameters', 'parameters', 'p0640', 'Current limit', True))
        self.assertEqual((f['code'], f['name'], f['entries'], f['line']), ('F99999', '', 1, 9999), 'indexul vaultq mai vechi decat oglinda: codul din titlu')

    def test_nota_dintr_o_familie_necunoscuta_si_din_personal_n_are_familie(self):
        with vaultq(hit('personal', 'X', 'wiki/personal/x.md', 1), hit('job', 'Index', 'wiki/job/index.md', 1),
                    hit('job', 'Meta', 'wiki/job/meta/standard.md', 1), hit('job', 'Y', 'wiki/job/nu-e-familie/a.md', 1)):
            d = self.lista(self.find(q='x', kinds='note', token=FULL))
        self.assertEqual([(r['path'], r['family']) for r in d['results']],
                         [('wiki/personal/x.md', None), ('wiki/job/index.md', None), ('wiki/job/meta/standard.md', None),
                          ('wiki/job/nu-e-familie/a.md', None)])

    def test_cel_mult_n_pe_fel_si_kinds(self):
        note = [hit('job', 'N%d' % i, 'wiki/job/demo-drive-x1/n%d.md' % i, 1) for i in range(5)]
        with vaultq(*note) as ruleaza:
            d = self.lista(self.find(q='x1', n='2', token=FULL))
            self.assertEqual([r['kind'] for r in d['results']], ['note', 'note', 'manual', 'manual'])
            self.assertEqual(d['counts'], {'note': 2, 'code': 0, 'manual': 2})
            self.lista(self.find(q='x1', kinds='manual', token=FULL))
            self.assertEqual(ruleaza.call_count, 1, 'doar manuale: vaultq nu mai porneste')
        argv = ruleaza.call_args.args[1]
        self.assertEqual(argv, ['tools/vaultq.py', '-n', '100', '--', 'x1'])

    # ---------------------------------------------------------------- proiect

    def test_proiectul_aduce_inainte_nota_codul_si_manualul_lui(self):
        # `acme/2026-pif-linie` are familiile demo-drive-x1 si demo-drive-y2.
        lf = linie_din(FAULTS_X1, '| F07801 |')
        hituri = (hit('job', 'Alta nota', 'wiki/job/demo-drive-x2/commissioning.md', 1),
                  hit('job', 'X1 comisionare', X1 + 'commissioning.md', 3),
                  hit('job', 'Dosar', 'wiki/job/projects/acme/2026-pif-linie/jurnal.md', 1),
                  hit('job', 'Alt proiect', 'wiki/job/projects/globex/2026-retrofit/README.md', 1),
                  hit('job', 'x2 › Fault & Warning Codes › F07801', 'wiki/job/demo-drive-x2/fault-codes.md', linie_din(FAULTS_X2, '| F07801 |')),
                  hit('job', 'demo-drive-x1 › Fault & Warning Codes › F07801', X1 + 'fault-codes.md', lf))
        with vaultq(*hituri):
            d = self.lista(self.find(q='F07801', project=PROIECT, token=FULL))
        self.assertEqual(d['project'], {'path': PROIECT, 'title': 'PIF linie Acme', 'families': ['demo-drive-x1', 'demo-drive-y2']})
        self.assertEqual([(r['kind'], r['path'], r.get('code'), r['in_project']) for r in d['results']], [
            ('code', X1 + 'fault-codes.md', 'F07801', True),
            ('code', X1 + 'fault-codes.md', 'F078010', True),
            ('note', X1 + 'commissioning.md', None, True),
            ('note', 'wiki/job/projects/acme/2026-pif-linie/jurnal.md', None, True),
            ('code', 'wiki/job/demo-drive-x2/fault-codes.md', 'F07801', False),
            ('note', 'wiki/job/demo-drive-x2/commissioning.md', None, False),
            ('note', 'wiki/job/projects/globex/2026-retrofit/README.md', None, False)],
            'in proiect intai (coduri, apoi note in ordinea motorului), apoi restul; nota din familie si cea din dosarul proiectului sunt amandoua in proiect; '
            'codul din proiect cu prefix (F078010) vine din cautarea exacta in tabelele familiilor lui')

    def test_proiectul_se_cere_si_dupa_dosar_si_dupa_dashboard_id(self):
        for valoare in (PROIECT, 'wiki/job/projects/acme/2026-pif-linie', 'wiki/job/projects/acme/2026-pif-linie/', ID_PROIECT):
            with self.subTest(project=valoare), vaultq():
                d = self.lista(self.find(q='demo', project=valoare, token=FULL))
                self.assertEqual(d['project']['path'], PROIECT)

    def test_proiect_necunoscut_nu_strica_cautarea(self):
        for valoare in ('wiki/job/projects/acme/nu-exista/README.md', 'id-necunoscut', 'wiki/job/demo-drive-x1/commissioning.md'):
            with self.subTest(project=valoare), vaultq(hit('job', 'N', X1 + 'a.md', 1)):
                d = self.lista(self.find(q='x', project=valoare, token=FULL))
                self.assertIsNone(d['project'])
                self.assertEqual(d['counts']['note'], 1)

    def test_codul_exact_din_familiile_proiectului_vine_chiar_daca_motorul_nu_l_a_dat(self):
        with vaultq():
            d = self.lista(self.find(q='p0640', project=PROIECT, kinds='code', token=FULL))
            fara = self.lista(self.find(q='p0640', kinds='code', token=FULL))
        self.assertEqual([(r['code'], r['table'], r['in_project']) for r in d['results']], [('p0640', 'parameters', True)])
        self.assertEqual(fara['results'], [], 'fara proiect nu stim in ce familie sa cautam: doar motorul')

    def test_manualele_familiilor_proiectului_primele(self):
        with vaultq():
            d = self.lista(self.find(q='demo drive', kinds='manual', project='wiki/job/projects/acme/2025-service-pompa/README.md', token=FULL))
            fara = self.lista(self.find(q='demo drive', kinds='manual', token=FULL))
            y2 = self.lista(self.find(q='demo drive', kinds='manual', project=PROIECT, token=FULL))
        # acme/2025-service-pompa: familiile x2 si x1; acme/2026-pif-linie: x1 si y2.
        self.assertEqual([(r['family'], r['in_project']) for r in d['results']], [('demo-drive-x1', True)] * 4 + [('demo-drive-y2', False)])
        self.assertEqual(sorted((r['family'], r['in_project']) for r in y2['results']), [('demo-drive-x1', True)] * 4 + [('demo-drive-y2', True)],
                         'ambele familii ale proiectului sunt in proiect; ordinea dintre ele e cea a scorului')
        self.assertEqual(sorted(r['family'] for r in fara['results']), ['demo-drive-x1'] * 4 + ['demo-drive-y2'])
        self.assertFalse(any(r['in_project'] for r in fara['results']))

    # ---------------------------------------------------------------- manuale

    def test_manualul_are_titlu_familie_editie_data_pagini(self):
        with vaultq():
            d = self.lista(self.find(q='hardware manual', kinds='manual', token=FULL))
        self.assertEqual(d['results'], [{
            'kind': 'manual', 'path': 'raw/demo-drive-x1/sub/Hardware_Manual_3AXD500_RevG.pdf', 'title': 'Hardware Manual',
            'family': 'demo-drive-x1', 'family_title': 'Demo Drive X1', 'doc': '3AXD500', 'edition': 'G', 'date': None, 'pages': 502,
            'current': True, 'in_project': False}], 'data care nu arata a data iese null; numarul documentului si RevX nu raman in titlu')

    def test_editia_inlocuita_vine_dupa_cea_curenta(self):
        with vaultq():
            d = self.lista(self.find(q='doc-a', kinds='manual', token=FULL))
        self.assertEqual([(r['path'], r['edition'], r['date'], r['current']) for r in d['results']], [
            ('raw/demo-drive-x1/manual-a.pdf', 'B', '2020-03-01', True),
            ('raw/demo-drive-x1/vechi_RevA.pdf', 'A', '2018-05', False)])

    def test_cuvintele_se_potrivesc_in_nume_document_sau_familie_fara_diacritice(self):
        with vaultq():
            for q, asteptat in (('MANUAL', 3), ('drive x1', 4), ('DEMO drive x1 hardware', 1), ('hardwäre', 1), ('3axd', 1), ('doc a', 2),
                                ('ȘUTU', 0), ('nu-exista', 0), ('a', 0), ('x', 0), ('manual zzz', 0), ('pdf', 0)):
                with self.subTest(q=q):
                    d = self.lista(self.find(q=q, kinds='manual', token=FULL))
                    self.assertEqual(len(d['results']), asteptat, [r['path'] for r in d['results']])

    def test_cuvantul_intreg_bate_o_bucata_de_cuvant(self):
        with vaultq():
            d = self.lista(self.find(q='manual a', kinds='manual', token=FULL))
        self.assertEqual(d['results'][0]['path'], 'raw/demo-drive-x1/manual-a.pdf', '"a" intreg in numele manual-a.pdf')

    def test_numele_afisat_al_familiei_se_potriveste(self):
        with vaultq():
            d = self.lista(self.find(q='demo drive x1 hardware', kinds='manual', token=FULL))
        self.assertEqual([r['path'] for r in d['results']], ['raw/demo-drive-x1/sub/Hardware_Manual_3AXD500_RevG.pdf'])
        self.assertEqual(d['results'][0]['family_title'], 'Demo Drive X1')

    def test_doar_pdf_din_dosarele_de_familie(self):
        with vaultq():
            d = self.lista(self.find(q='x1', kinds='manual', token=FULL))
        cai = {r['path'] for r in d['results']}
        self.assertNotIn('raw/clienti/plan-x1.pdf', cai, 'dosarul de clienti nu e manual')
        self.assertNotIn('raw/demo-drive-x1/lista-x1.txt', cai)
        self.assertEqual(len(cai), 4)

    # ---------------------------------------------------------------- dispozitiv

    def test_dispozitivul_nu_vede_manuale_note_tabele_sau_proiecte_excluse(self):
        hituri = (hit('job', 'Secret', 'wiki/job/demo-secret/commissioning.md', 2),
                  hit('job', 'demo-secret › Fault & Warning Codes › F1', 'wiki/job/demo-secret/fault-codes.md', 5),
                  hit('job', 'Privat', 'wiki/job/projects/zeta-secret/2026-privat/README.md', 1),
                  hit('job', 'Nota', X1 + 'commissioning.md', 3))
        with vaultq(*hituri):
            dispozitiv = self.lista(self.find(q='secret', token=DEVICE))
            masina = self.lista(self.find(q='secret', token=FULL))
        self.assertEqual([r['path'] for r in dispozitiv['results'] if r['kind'] == 'note'], [X1 + 'commissioning.md'])
        self.assertEqual([r['kind'] for r in dispozitiv['results']], ['note'], 'nici tabelul exclus, nici manualul s.pdf')
        cai = {r['path'] for r in masina['results']}
        self.assertTrue({'wiki/job/demo-secret/commissioning.md', 'wiki/job/projects/zeta-secret/2026-privat/README.md'} <= cai)
        with vaultq():
            self.assertEqual(self.lista(self.find(q='s', kinds='manual', token=DEVICE))['results'], [])
            m = self.lista(self.find(q='demo secret', kinds='manual', token=FULL))
            self.assertEqual([r['path'] for r in m['results']], ['raw/demo-secret/s.pdf'])
            self.assertEqual(self.lista(self.find(q='demo secret', kinds='manual', token=DEVICE))['results'], [])

    def test_proiectul_exclus_nu_da_context_dispozitivului(self):
        zeta = 'wiki/job/projects/zeta-secret/2026-privat/README.md'
        with vaultq():
            self.assertIsNone(self.lista(self.find(q='x1', project=zeta, token=DEVICE))['project'])
            self.assertEqual(self.lista(self.find(q='x1', project=zeta, token=FULL))['project']['path'], zeta)

    # ---------------------------------------------------------------- erori

    def test_validarea_parametrilor(self):
        with vaultq() as ruleaza:
            for params in ({'q': ''}, {'q': 'x' * 201}, {'q': 'a\x00b'}, {'n': 'abc'}, {'kinds': ''}, {'kinds': 'note,tool'}, {'kinds': 'note,,code'},
                           {'project': 'a b'}, {'project': '../x/README.md'}, {'project': 'x' * 65}, {'project': 'wiki/job/.ascuns/README.md'}):
                with self.subTest(params=params):
                    r = self.find(token=FULL, **params)
                    self.assertEqual(r.status_code, 400, params)
                    self.assertIn('code', r.get_json())
            r = self.get('/api/vault/find', token=FULL)
            self.assertEqual((r.status_code, r.get_json()['code']), (400, 'lipseste_q'))
            self.assertEqual(ruleaza.call_count, 0)
            self.lista(self.find(token=FULL, n='999'))

    def test_codurile_de_eroare_ale_parametrilor(self):
        with vaultq():
            self.assertEqual(self.find(token=FULL, kinds='x').get_json()['code'], 'kinds_invalid')
            self.assertEqual(self.find(token=FULL, project='a b').get_json()['code'], 'project_invalid')

    def test_fara_token_401_si_fara_vault_400(self):
        self.assertEqual(self.get('/api/vault/find', token=None, query_string={'q': 'x'}).status_code, 401)
        from utils import set_app_setting
        set_app_setting('obsidian_vault_path', '')
        vault._manifest_cache.update(vault=None)
        r = self.find(token=FULL)
        self.assertEqual((r.status_code, r.get_json()['code']), (400, 'vault_neconfigurat'))

    def test_motorul_cade_cu_cod_stabil(self):
        with mock.patch.object(vault, '_ruleaza_script', side_effect=vault.Refuz(504, 'timeout', 'depasit')):
            r = self.find(token=FULL)
            self.assertEqual((r.status_code, r.get_json()['code']), (504, 'timeout'))
            self.assertEqual(self.find(token=FULL, kinds='manual').status_code, 200, 'doar manuale: motorul nu e chemat')
        with mock.patch.object(vault, '_ruleaza_script', return_value=(3, '', 'boom')):
            r = self.find(token=FULL)
            self.assertEqual((r.status_code, r.get_json()['code']), (502, 'cautare_esuata'))

    def test_manifest_lipsa_sau_stricat_nu_strica_manualele(self):
        scrie(self.vault, 'references/data/raw-manifest.jsonl', 'nu e json\n{"path": 5}\n')
        self.seteaza_oglinda(self.vault)
        with vaultq():
            d = self.lista(self.find(q='manual-a', kinds='manual', token=FULL))
        self.assertEqual({(r['edition'], r['date'], r['pages'], r['current']) for r in d['results']}, {(None, None, None, True)})
        self.assertIn('raw/demo-drive-x1/manual-a.pdf', [r['path'] for r in d['results']])

    def test_editiile_se_reciteasc_cand_manifestul_se_schimba(self):
        with vaultq():
            self.assertTrue(self.lista(self.find(q='vechi', kinds='manual', token=FULL))['results'][0]['current'] is False)
            scrie(self.vault, 'references/data/raw-manifest.jsonl', json.dumps({'path': 'demo-drive-x1/vechi_RevA.pdf', 'rev': 'A'}) + '\n')
            d = self.lista(self.find(q='vechi', kinds='manual', token=FULL))
        self.assertTrue(d['results'][0]['current'], 'manifestul nou nu mai spune ca o editie mai noua o inlocuieste')

    # ---------------------------------------------------------------- ce nu s-a schimbat

    def test_search_ramane_cum_era(self):
        with vaultq(hit('job', 'Titlu A', 'wiki/job/a.md', 3, 'x >>y<<')):
            d = self.get('/api/vault/search', token=FULL, query_string={'q': 'a'}).get_json()
        self.assertEqual(d, {'query': 'a', 'count': 1, 'results': [{'path': 'wiki/job/a.md', 'line': 3, 'title': 'Titlu A', 'snippet': 'x y', 'zone': 'job'}]})


if __name__ == '__main__':
    unittest.main()
