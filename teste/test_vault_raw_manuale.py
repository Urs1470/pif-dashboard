"""Familiile de manuale sub `raw/manuale/<familie>/` (asezarea din 2026-12-13), alaturi de cea veche, `raw/<familie>/`.

Pazite aici, toate tacute daca se strica:
  - dupa mutarea arhivei, pagina de pornire numara manualele fiecarei familii, pagina de familie le listeaza si cautarea le gaseste,
    cu familia citita din `raw/manuale/<familie>/`, nu `manuale`;
  - cat timp arhiva e pe jumatate mutata, o familie se citeste din ambele locuri;
  - `GET /api/vault/raw?dir=<familie>`, cum cere pagina de familie a unui Torqa mai vechi, da folderul mutat, cu `dir` cel nou;
  - un fisier pus direct in `raw/manuale/` nu face o familie, iar dosarele care nu sunt manuale raman pe dinafara.
Oglinda git si `raw/` sunt cele de proba din `test_vault_acasa`, cu familiile mutate la `setUp`.
"""

import json
import os
import unittest
from unittest import mock

from _aplicatia import FULL

from blueprints import vault
from test_vault_acasa import CuOglinda, RAW, scrie

PDF = b'%PDF-1.4\n%%EOF\n'


def vaultq():
    return mock.patch.object(vault, '_ruleaza_script', return_value=(0, '', ''))


class Pure(unittest.TestCase):

    def test_familia_din_ambele_asezari(self):
        for cale, asteptat in (
                ('raw/manuale/fam-a/x.pdf', ('fam-a', ['x.pdf'])),
                ('raw/manuale/fam-a/sub/x.pdf', ('fam-a', ['sub', 'x.pdf'])),
                ('raw/fam-a/x.pdf', ('fam-a', ['x.pdf'])),
                ('raw/fam-a/sub/x.pdf', ('fam-a', ['sub', 'x.pdf'])),
                ('raw/manuale/x.pdf', (None, [])),
                ('raw/x.pdf', (None, []))):
            with self.subTest(cale=cale):
                self.assertEqual(vault._familie_din_raw(cale), asteptat)

    def test_numaratoarea_pe_familie_aduna_cele_doua_locuri(self):
        existente = [{'path': p} for p in ('raw/manuale/fam-a/x.pdf', 'raw/fam-a/y.pdf', 'raw/manuale/fam-b/s/z.pdf', 'raw/manuale/liber.pdf',
                                           'raw/liber.pdf')]
        self.assertEqual(vault._manuale_pe_familie(existente), {'fam-a': 2, 'fam-b': 1})


class Mutate(CuOglinda):
    """Toate familiile sunt sub `raw/manuale/`."""

    def setUp(self):
        super().setUp()
        os.makedirs(os.path.join(self.insync, 'manuale'))
        for familie in sorted({rel.split('/')[0] for rel in RAW}):
            os.rename(os.path.join(self.insync, familie), os.path.join(self.insync, 'manuale', familie))
        manifest = [{'path': 'manuale/demo-drive-x1/manual-a.pdf', 'pages': 14, 'doc': 'DOC-A', 'rev': 'B'}]
        scrie(self.vault, 'references/data/raw-manifest.jsonl', '\n'.join(json.dumps(r) for r in manifest) + '\n')
        self.seteaza_oglinda(self.vault)

    def familie(self, slug):
        r = self.get('/api/vault/family', token=FULL, query_string={'family': slug})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def raw(self, **q):
        return self.get('/api/vault/raw', token=FULL, query_string=q)

    def test_pagina_de_pornire_numara_manualele_familiilor(self):
        fam = {f['family']: f['manuals'] for f in self.get('/api/vault/home', token=FULL).get_json()['families']}
        self.assertEqual((fam['demo-drive-x1'], fam['demo-drive-x2'], fam['demo-drive-y2']), (2, 0, 1))
        self.assertNotIn('manuale', fam)

    def test_pagina_de_familie_listeaza_manualele_mutate(self):
        self.assertEqual(self.familie('demo-drive-x1')['manuals'], [
            {'path': 'raw/manuale/demo-drive-x1/manual-a.pdf', 'name': 'manual-a.pdf', 'ext': 'pdf', 'size': len(PDF), 'pages': 14,
             'doc': 'DOC-A', 'rev': 'B'},
            {'path': 'raw/manuale/demo-drive-x1/sub/manual-b.pdf', 'name': 'manual-b.pdf', 'ext': 'pdf', 'size': len(PDF), 'pages': None,
             'doc': None, 'rev': None}])

    def test_o_familie_pe_jumatate_mutata_se_citeste_din_ambele_locuri(self):
        scrie(self.insync, 'demo-drive-x1/ramas.pdf', PDF)
        self.seteaza_oglinda(self.vault)
        self.assertEqual([m['path'] for m in self.familie('demo-drive-x1')['manuals']], [
            'raw/demo-drive-x1/ramas.pdf', 'raw/manuale/demo-drive-x1/manual-a.pdf', 'raw/manuale/demo-drive-x1/sub/manual-b.pdf'])
        fam = {f['family']: f['manuals'] for f in self.get('/api/vault/home', token=FULL).get_json()['families']}
        self.assertEqual(fam['demo-drive-x1'], 3)

    def test_cautarea_gaseste_manualul_cu_familia_lui(self):
        with vaultq():
            r = self.get('/api/vault/find', token=FULL, query_string={'q': 'manual', 'kinds': 'manual'})
            dupa_familie = self.get('/api/vault/find', token=FULL, query_string={'q': 'demo drive y2', 'kinds': 'manual'})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(sorted((x['path'], x['family'], x['family_title'], x['title']) for x in r.get_json()['results']), [
            ('raw/manuale/demo-drive-x1/manual-a.pdf', 'demo-drive-x1', 'Demo Drive X1', 'manual-a'),
            ('raw/manuale/demo-drive-x1/sub/manual-b.pdf', 'demo-drive-x1', 'Demo Drive X1', 'manual-b')])
        self.assertEqual([x['path'] for x in dupa_familie.get_json()['results']], ['raw/manuale/demo-drive-y2/y.pdf'])

    def test_cautarea_nu_ia_manuale_drept_familie_si_lasa_afara_ce_nu_e_manual(self):
        scrie(self.insync, 'manuale/liber-x1.pdf', PDF)
        scrie(self.insync, 'projects/acme/plan-x1.pdf', PDF)
        scrie(self.insync, 'manuale/projects/plan-x1.pdf', PDF)
        self.seteaza_oglinda(self.vault)
        with vaultq():
            d = self.get('/api/vault/find', token=FULL, query_string={'q': 'x1', 'kinds': 'manual'}).get_json()
        self.assertEqual({x['family'] for x in d['results']}, {'demo-drive-x1'})
        self.assertEqual(len(d['results']), 2)

    def test_folderul_cerut_cu_numele_vechi_da_pe_cel_mutat(self):
        vechi = self.raw(dir='demo-drive-x1')
        self.assertEqual(vechi.status_code, 200, vechi.get_data(as_text=True))
        j = vechi.get_json()
        self.assertEqual((j['dir'], j['count'], j['folders']), ('manuale/demo-drive-x1', 2, [{'name': 'sub', 'count': 1}]))
        self.assertEqual([f['path'] for f in j['files']], ['raw/manuale/demo-drive-x1/manual-a.pdf'])
        self.assertEqual(self.raw(dir='manuale/demo-drive-x1').get_json(), j)
        self.assertEqual(self.raw(dir='demo-drive-x1/sub').status_code, 404, 'doar familia insasi are nume vechi')
        self.assertEqual(self.raw(dir='nu-exista').status_code, 404)

    def test_folderul_vechi_care_mai_are_fisiere_ramane_el(self):
        scrie(self.insync, 'demo-drive-x1/ramas.pdf', PDF)
        self.seteaza_oglinda(self.vault)
        j = self.raw(dir='demo-drive-x1').get_json()
        self.assertEqual((j['dir'], [f['path'] for f in j['files']]), ('demo-drive-x1', ['raw/demo-drive-x1/ramas.pdf']))

    def test_radacina_arata_folderul_manuale(self):
        j = self.raw().get_json()
        self.assertEqual(j['folders'], [{'name': 'manuale', 'count': 4}])


if __name__ == '__main__':
    unittest.main()
