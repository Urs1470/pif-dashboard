"""Familiile de echipament sub `wiki/job/echipamente/<familie>/` (grupele din 2026-12-15), alaturi de asezarea veche, `wiki/job/<familie>/`.

Pazite aici, toate tacute daca se strica:
  - dupa mutare, pagina de pornire are aceleasi familii, cu aceleasi numaratori si tabele, iar `echipamente` si `cunostinte` nu sunt familii;
  - pagina de familie da notele cu acelasi `role` si tabelele din dosarul nou;
  - `/api/vault/code` gaseste randurile si mentiunile in dosarul nou, notele familiei intai;
  - cautarea recunoaste un hit din tabelul mutat ca cod, iar o nota mutata isi pastreaza familia;
  - cat timp mutarea e pe jumatate, familiile se citesc din ambele locuri;
  - dispozitivul nu vede o familie exclusa, fie pe calea noua, fie pe cea veche.
Oglinda git e cea de proba din `test_vault_acasa`, reasezata la `setUp`.
"""

import os
import unittest
from unittest import mock

from _aplicatia import DEVICE, FULL

from blueprints import vault
from test_vault_acasa import FAULTS_X1, CuOglinda, comite, git, linie_din, scrie

E = 'wiki/job/echipamente/'
X1 = E + 'demo-drive-x1/'


def vaultq(*hituri):
    return mock.patch.object(vault, '_ruleaza_script', return_value=(0, ''.join(hituri), ''))


def hit(zona, titlu, cale, linie, snippet='fragment'):
    return ' [%s] %s\n    %s:%d\n    %s\n\n' % (zona, titlu, cale, linie, snippet)


class Pure(unittest.TestCase):

    def test_familia_din_ambele_asezari(self):
        for cale, asteptat in (
                ('wiki/job/echipamente/fam-a/commissioning.md', ('fam-a', 'wiki/job/echipamente/fam-a/')),
                ('wiki/job/echipamente/fam-a/cases/c.md', ('fam-a', 'wiki/job/echipamente/fam-a/')),
                ('wiki/job/fam-a/commissioning.md', ('fam-a', 'wiki/job/fam-a/')),
                ('wiki/job/echipamente/index.md', (None, None)),
                ('wiki/job/echipamente/motoare/x.md', (None, None)),
                ('wiki/job/cunostinte/theory/x.md', (None, None)),
                ('wiki/job/team/ofertare-support/x.md', (None, None)),
                ('wiki/job/projects/acme/p/README.md', (None, None)),
                ('wiki/job/index.md', (None, None)),
                ('wiki/personal/fam-a/x.md', (None, None))):
            with self.subTest(cale=cale):
                self.assertEqual(vault._familie_din_job(cale), asteptat)


class Mutate(CuOglinda):
    """Familiile sunt sub `wiki/job/echipamente/`, o tema sub `wiki/job/cunostinte/`."""

    MUTA = ('demo-drive-x1', 'demo-drive-x2', 'demo-drive-y2', 'demo-secret')

    def setUp(self):
        super().setUp()
        self.reaseaza(self.MUTA)

    def reaseaza(self, familii):
        os.makedirs(os.path.join(self.vault, *E.split('/')), exist_ok=True)
        for f in familii:
            git(self.vault, 'mv', 'wiki/job/' + f, E + f)
        git(self.vault, 'mv', 'wiki/job/meta', 'wiki/job/cunostinte')
        lista = 'wiki/job/echipamente/demo-secret/\nwiki/job/projects/zeta-secret/\nraw/demo-secret/\nreferences/privat.md\n'
        scrie(self.vault, 'references/vault-exclude.txt', lista)
        comite(self.vault, 'grupe', self.acum, 'references/vault-exclude.txt')
        self.seteaza_oglinda(self.vault)

    def acasa(self, token=FULL):
        return {f['family']: f for f in self.get('/api/vault/home', token=token).get_json()['families']}

    def test_pagina_de_pornire_are_aceleasi_familii(self):
        fam = self.acasa()
        self.assertEqual(sorted(fam), ['demo-drive-x1', 'demo-drive-x2', 'demo-drive-y2', 'demo-secret'])
        self.assertEqual(fam['demo-drive-x1'], {
            'family': 'demo-drive-x1', 'title': 'Demo Drive X1', 'notes': 7, 'projects': 4, 'manuals': 2,
            'has_faults': True, 'has_parameters': True})
        self.assertEqual((fam['demo-drive-x2']['has_faults'], fam['demo-drive-x2']['has_parameters']), (True, False))

    def test_pagina_de_familie_din_dosarul_nou(self):
        r = self.get('/api/vault/family', token=FULL, query_string={'family': 'demo-drive-x1'})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        d = r.get_json()
        self.assertEqual([n['role'] for n in d['notes']], ['cases/caz-1', 'commissioning', 'fault-codes', 'hardware', 'index', 'nou',
                                                           'parameters'])
        self.assertEqual(d['notes'][1]['path'], X1 + 'commissioning.md')
        self.assertEqual((d['tables']['faults']['path'], d['tables']['parameters']['path']), (X1 + 'fault-codes.md', X1 + 'parameters.md'))
        self.assertEqual(d['tables']['faults']['rows'], 5)

    def test_codul_si_mentiunile_din_dosarul_nou(self):
        d = self.get('/api/vault/code', token=FULL, query_string={'family': 'demo-drive-x1', 'q': 'F07801'}).get_json()
        self.assertEqual((d['rows'][0]['path'], d['rows'][0]['line']), (X1 + 'fault-codes.md', linie_din(FAULTS_X1, '| F07801 |')))
        locuri = [m['path'] for m in d['mentions']]
        self.assertEqual(locuri[:3], [X1 + 'cases/caz-1.md', X1 + 'commissioning.md', X1 + 'commissioning.md'], 'notele familiei intai')
        self.assertIn(E + 'demo-drive-x2/fault-codes.md', locuri)

    def test_cautarea_recunoaste_tabelul_si_nota_mutate(self):
        lf = linie_din(FAULTS_X1, '| F07801 |')
        with vaultq(hit('job', 'Demo Drive X1 — Commissioning', X1 + 'commissioning.md', 3),
                    hit('job', 'demo-drive-x1 › Fault & Warning Codes › F07801', X1 + 'fault-codes.md', lf),
                    hit('job', 'Meta', 'wiki/job/cunostinte/standard.md', 1)):
            r = self.get('/api/vault/find', token=FULL, query_string={'q': 'F07801'})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        rez = r.get_json()['results']
        self.assertEqual([(x['kind'], x['path'], x['family']) for x in rez], [
            ('code', X1 + 'fault-codes.md', 'demo-drive-x1'),
            ('note', X1 + 'commissioning.md', 'demo-drive-x1'),
            ('note', 'wiki/job/cunostinte/standard.md', None)])
        self.assertEqual(rez[0]['name'], 'Drive: Motor overcurrent')

    def test_codul_din_familia_proiectului_fara_hit_de_la_motor(self):
        with vaultq():
            d = self.get('/api/vault/find', token=FULL, query_string={
                'q': 'F07801', 'kinds': 'code', 'project': 'wiki/job/projects/acme/2026-pif-linie/README.md'}).get_json()
        self.assertEqual([(x['code'], x['path'], x['in_project']) for x in d['results']][0], ('F07801', X1 + 'fault-codes.md', True))
        self.assertEqual({x['path'] for x in d['results']}, {X1 + 'fault-codes.md'})

    def test_dispozitivul_nu_vede_familia_exclusa_pe_calea_noua(self):
        self.assertNotIn('demo-secret', self.acasa(token=DEVICE))
        self.assertEqual(self.get('/api/vault/family', token=DEVICE, query_string={'family': 'demo-secret'}).status_code, 403)

    def test_regula_veche_exclude_si_familia_mutata(self):
        scrie(self.vault, 'references/vault-exclude.txt', 'wiki/job/demo-secret/\n')
        comite(self.vault, 'regula veche', self.acum, 'references/vault-exclude.txt')
        self.seteaza_oglinda(self.vault)
        self.assertNotIn('demo-secret', self.acasa(token=DEVICE))
        self.assertEqual(self.get('/api/vault/family', token=DEVICE, query_string={'family': 'demo-secret'}).status_code, 403)


class PeJumatate(Mutate):
    """Doar x1 si y2 s-au mutat; x2 si familia secreta au ramas in `wiki/job/`."""

    MUTA = ('demo-drive-x1', 'demo-drive-y2')

    def test_pagina_de_pornire_are_aceleasi_familii(self):
        fam = self.acasa()
        self.assertEqual(sorted(fam), ['demo-drive-x1', 'demo-drive-x2', 'demo-drive-y2', 'demo-secret'])
        self.assertEqual((fam['demo-drive-x2']['notes'], fam['demo-drive-x2']['has_faults']), (2, True))

    def test_pagina_de_familie_din_dosarul_nou(self):
        super().test_pagina_de_familie_din_dosarul_nou()
        d = self.get('/api/vault/family', token=FULL, query_string={'family': 'demo-drive-x2'}).get_json()
        self.assertEqual(d['tables']['faults']['path'], 'wiki/job/demo-drive-x2/fault-codes.md')

    def test_codul_si_mentiunile_din_dosarul_nou(self):
        d = self.get('/api/vault/code', token=FULL, query_string={'family': 'demo-drive-x1', 'q': 'F07801'}).get_json()
        self.assertEqual(d['rows'][0]['path'], X1 + 'fault-codes.md')
        self.assertIn('wiki/job/demo-drive-x2/fault-codes.md', [m['path'] for m in d['mentions']])

    def test_dispozitivul_nu_vede_familia_exclusa_pe_calea_noua(self):
        scrie(self.vault, 'references/vault-exclude.txt', 'wiki/job/demo-secret/\n')
        comite(self.vault, 'regula', self.acum, 'references/vault-exclude.txt')
        self.seteaza_oglinda(self.vault)
        self.assertNotIn('demo-secret', self.acasa(token=DEVICE))

    def test_o_familie_cu_note_in_ambele_locuri_ia_dosarul_nou(self):
        scrie(self.vault, 'wiki/job/demo-drive-x1/ramas.md', '# Ramas\n')
        comite(self.vault, 'ramas', self.acum, 'wiki/job/demo-drive-x1/ramas.md')
        self.seteaza_oglinda(self.vault)
        d = self.get('/api/vault/family', token=FULL, query_string={'family': 'demo-drive-x1'}).get_json()
        self.assertIn(('wiki/job/demo-drive-x1/ramas.md', 'ramas'), [(n['path'], n['role']) for n in d['notes']])
        self.assertEqual(d['tables']['faults']['path'], X1 + 'fault-codes.md')


if __name__ == '__main__':
    unittest.main()
