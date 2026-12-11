"""Rutele de citire noi ale cititorului de vault (`blueprints/vault.py`): `/api/vault/home`, `/family`, `/code` si lista „Recent” de pe server
(`GET`/`PUT /api/vault/recent`).

Pazite aici, toate tacute daca se strica:
  - forma raspunsurilor (de ea depinde Torqa) pe o oglinda de proba: depozit git intr-un director temporar, date inventate;
  - tokenul de dispozitiv nu vede ce e pe lista de excluderi, pe nicio ruta noua (proiecte, familii, manuale, mentiuni, „Recent”);
  - `/code`: potrivirea exacta inaintea prefixului, un cod care e prefixul altuia nu e mentiune, tabelul se parseaza o data pe HEAD
    si se reface cand HEAD se schimba;
  - „nou in vault” dupa git-ul oglinzii, si ce face pe o oglinda superficiala (`fetch --depth 1`, ca pe server);
  - „Recent”: unirea, validarile (400), tokenul lipsa (401), dispozitivul poate scrie DOAR aici sub `/api/vault/`, cheia nu strica `/api/backup`.
"""

import json
import os
import subprocess
import time
import unicodedata
import unittest
from datetime import datetime, timezone
from unittest import mock

from _aplicatia import CuAplicatia, DEVICE, FULL
from _baza import Test

from blueprints import obsidian, vault

LISTA = ('# proba\n'
         'wiki/job/demo-secret/\n'
         'wiki/job/projects/zeta-secret/\n'
         'raw/demo-secret/\n'
         'references/privat.md\n')

FAULTS_X1 = '''# Fault & Warning Codes

> **Topic:** demo-drive-x1
> **Ediția-sursă:** DEMO X1 List Manual 01/2020, DOC-123, FW 1.0 (`abcd1234`) — numerele din coloana Pag. sunt pagini din ediția asta,
> nu din manualul din raw/.

5 codes.

| Cod | Nume | Cauză | Remediu | Pag. |
|---|---|---|---|---|
| F07800 | Drive: No power unit | cauza a | remediu a | 10 |
| F07801 | Drive: Motor overcurrent | limita prea mica, vezi \\| si r0052 | verifica p0640 | 11 |
| F078010 | Cod lung, nu mentiune | cauza | remediu | 12 |
| F07802 | Drive: Not ready | dupa F07801 apare si asta. | remediu | 13 |
| 0x2C01 / 11265 | Lenze-like | cauza | remediu | 14 |
'''

PARAMS_X1 = '''# Parameters

> **Topic:** demo-drive-x1
> **Ediția-sursă:** DEMO X1 List Manual 01/2020, DOC-123, FW 1.0 (`abcd1234`) — numerele din coloana Pag. sunt pagini din ediția asta,
> nu din manualul din raw/. **Tabelul nu se mai întreține** (baza e înghețată), citește manualul curent.

## Grupa A (3)

| Param | Descriere | Unit | Pag. |
|---|---|---|---|
| 01.07 | Motor current | A | 5 |
| 01.071 | Alt parametru | A | 5 |
| 101.07 | Alt parametru | A | 6 |

## Grupa B (1)

| Param | Descriere | Default | Min | Max | Unit | Pag. |
|---|---|---|---|---|---|---|
| p0640 | Current limit | 1.5 | 0 | 9 | A | 7 |
'''

FAULTS_X2 = '''# Fault & Warning Codes

> **Compilat din** `references/data/claims/demo.jsonl` cu `python tools/claims.py compile`. Nu se editeaza de mana.
> **Sursa:** 3AUA0000085967 Rev Y, firmware 3.4x+, fișierul din `raw/` cu sha256 `f5f3751af080…`. Coloana Pag. e pagina din acest fisier.

| Cod | Nume | Cauză | Remediu | Pag. |
|---|---|---|---|---|
| F07801 | Alta familie, acelasi cod | cauza | remediu | 3 |
'''

# Ca tabelul Siemens real: trei sectiuni H2 cu numar in titlu, 8 coloane (doua lungi: Cauza, Remediu), F07900 pe doua randuri alaturate.
FAULTS_S = '''# Fault & Warning Codes

> **Ediția-sursă:** DEMO S List Manual 04/2014, DOC-9 (`ffff0000`)

## Faults (4)

| Cod | Nume | Cauză | Remediu | Reacție | Confirmare | Aux / detalii | Pag. |
|---|---|---|---|---|---|---|---|
| F05050 | Parallel circuit: Pulse enable | A power unit signals ... | The power unit is defective. | Infeed: OFF2 (NONE, OFF1)<br>Vector: OFF2 | IMMEDIATELY | fault value: Number | 2452 |
| F07900 | Drive: Motor blocked/speed controller at its limit | Motor has been operating at the torque limit.<br>p2175. | Check p2177. | OFF2 | IMMEDIATELY |  | 2500 |
| F07900 | Drive: Motor blocked | Motor has been operating at the torque limit. | Check p2177 too. | NONE | POWER ON |  | 2501 |
| F07901 | Drive: Motor overspeed | cauza | remediu | OFF2 | IMMEDIATELY | | 2502 |

## Alarms (2)

| Cod | Nume | Cauză | Remediu | Reacție | Confirmare | Aux / detalii | Pag. |
|---|---|---|---|---|---|---|---|
| A01000 | Alarm: Cooling | cauza | remediu | NONE | NONE | | 2600 |
| A01001 | Alarm: Fan | cauza | remediu | NONE | NONE | | 2601 |

## Safety messages (1)

| Cod | Nume | Cauză | Remediu | Reacție | Confirmare | Aux / detalii | Pag. |
|---|---|---|---|---|---|---|---|
| C01700 | Safety: STO | cauza | remediu | STOP A | IMMEDIATELY | | 2700 |
'''

COMISIONARE = '''# Demo Drive X1 — Commissioning

Daca apare F07801 (overcurrent), verifica 01.07 si p0640.
Un alt cod: F078019 nu e F07801. Versiunea 1.01.07 nu e parametrul. Fault f07801 scris cu litere mici.
'''

NOTE = {
    'wiki/job/index.md': '# Index job\n',
    'wiki/job/demo-drive-x1/index.md': '# Demo Drive X1\n',
    'wiki/job/demo-drive-x1/commissioning.md': COMISIONARE,
    'wiki/job/demo-drive-x1/hardware.md': '# Hardware\nF078019 doar.\n',
    'wiki/job/demo-drive-x1/fault-codes.md': FAULTS_X1,
    'wiki/job/demo-drive-x1/parameters.md': PARAMS_X1,
    'wiki/job/demo-drive-x1/cases/caz-1.md': '# Caz 1\nF07801 la un client.\n',
    'wiki/job/demo-drive-x2/commissioning.md': '# X2\n',
    'wiki/job/demo-drive-x2/fault-codes.md': FAULTS_X2,
    'wiki/job/demo-drive-y2/commissioning.md': '# Y2 — Commissioning\n',
    'wiki/job/demo-secret/commissioning.md': '# Secret\nF07801 in familia secreta.\n',
    'wiki/job/meta/standard.md': '# Meta\n',
    'wiki/job/projects/_index.md': '# Proiecte\n',
    'wiki/job/projects/acme/2026-pif-linie/README.md': (
        '---\nclient: "Acme SRL"\nfamilii: [demo-drive-x1, demo-drive-y2]\nstatus: pregatire\n'
        'dashboard_id: 11111111-2222-3333-4444-555555555555\n---\n# PIF linie Acme\n'),
    'wiki/job/projects/acme/2025-service-pompa/README.md': (
        '---\nfamilii:\n  - demo-drive-x2\n  - "demo-drive-x1"\nstatus: finalizat\ndashboard_id: none\n---\n# Service pompa\n'),
    'wiki/job/projects/globex/2026-retrofit/README.md': (
        "---\nfamilii: ['demo-drive-x1']\nstatus: \"pregatire\"\ndashboard_id: 'id-vechi_01'\n---\nfara heading aici\n"),
    'wiki/job/projects/zeta-secret/2026-privat/README.md': (
        '---\nfamilii: [demo-drive-x1]\nstatus: pregatire\ndashboard_id: zzz\n---\n# Privat\nF07801 aici.\n'),
    'references/data/familii.json': json.dumps({'demo-drive-x1': '  Demo Drive X1 ', 'demo-drive-x2': 'x' * 81, 'demo-secret': 'Secret',
                                                'demo-drive-y2': '   ', 'meta': 5, 'alta': None}),
    'wiki/personal/x.md': '# Personal\n',
    'references/privat.md': '# Privat\n',
    'references/vault-exclude.txt': LISTA,
    'references/data/raw-manifest.jsonl': '\n'.join(json.dumps(r) for r in (
        {'path': 'demo-drive-x1/manual-a.pdf', 'pages': 14, 'doc': 'DOC-A', 'rev': 'B'},
        {'path': 'demo-secret/s.pdf', 'pages': 2},
    )) + '\n',
}
RAW = {
    'demo-drive-x1/manual-a.pdf': b'%PDF-1.4\n%%EOF\n',
    'demo-drive-x1/sub/manual-b.pdf': b'%PDF-1.4\n%%EOF\n',
    'demo-drive-y2/y.pdf': b'%PDF-1.4\n%%EOF\n',
    'demo-secret/s.pdf': b'%PDF-1.4\n%%EOF\n',
}

ZI = 86400


def scrie(baza, rel, continut):
    cale = os.path.join(baza, *rel.split('/'))
    os.makedirs(os.path.dirname(cale), exist_ok=True)
    with open(cale, 'wb') as fh:
        fh.write(continut if isinstance(continut, bytes) else continut.encode('utf-8'))
    return cale


def git(vault, *args, la=None):
    """`git` in oglinda; `la` = momentul comitului (epoch), ca „nou in vault” sa se poata proba."""
    env = dict(os.environ)
    if la is not None:
        env['GIT_AUTHOR_DATE'] = env['GIT_COMMITTER_DATE'] = '@%d +0000' % la
    r = subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', '-c', 'commit.gpgsign=false', *args],
                       cwd=vault, capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def comite(vault, mesaj, la, *cai):
    git(vault, 'add', '--', *cai)
    git(vault, 'commit', '-q', '-m', mesaj, la=la)


def oglinda_de_proba(radacina, acum):
    """(oglinda, insync). Istoricul: comitul de baza, acum 60 de zile; apoi o nota noua (-10 z), o modificare (-5 z), o modificare a
    notei noi (-2 z) si o nota in notes/ (-1 z), plus fisiere pe care „nou in vault” nu trebuie sa le arate."""
    oglinda = os.path.join(radacina, 'oglinda')
    insync = os.path.join(radacina, 'insync')
    os.makedirs(oglinda)
    for rel, c in NOTE.items():
        scrie(oglinda, rel, c)
    for rel, c in RAW.items():
        scrie(insync, rel, c)
    os.symlink(insync, os.path.join(oglinda, 'raw'))
    git(oglinda, 'init', '-q')
    comite(oglinda, 'baza', acum - 60 * ZI, *NOTE)
    scrie(oglinda, 'wiki/job/demo-drive-x1/nou.md', '# Nota noua\n')
    scrie(oglinda, 'references/ref.md', '# Ref\n')
    scrie(oglinda, 'wiki/job/demo-drive-x1/lista.txt', 'nu e nota\n')
    comite(oglinda, 'nota noua', acum - 10 * ZI, 'wiki/job/demo-drive-x1/nou.md', 'references/ref.md', 'wiki/job/demo-drive-x1/lista.txt')
    scrie(oglinda, 'wiki/job/demo-drive-x1/commissioning.md', COMISIONARE + 'Un rand nou.\n')
    comite(oglinda, 'modificare', acum - 5 * ZI, 'wiki/job/demo-drive-x1/commissioning.md')
    scrie(oglinda, 'wiki/job/demo-drive-x1/nou.md', '# Nota noua\nmai mult\n')
    comite(oglinda, 'modifica nota noua', acum - 2 * ZI, 'wiki/job/demo-drive-x1/nou.md')
    scrie(oglinda, 'notes/atomic/n2.md', '# Atomic 2\n')
    comite(oglinda, 'nota atomica', acum - 1 * ZI, 'notes/atomic/n2.md')
    return oglinda, insync


def linie_din(text, inceput):
    """Numarul (1-based) al primei linii din `text` care incepe cu `inceput`."""
    return next(i for i, l in enumerate(text.split('\n'), 1) if l.startswith(inceput))


def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def reseteaza_cache():
    obsidian._exclude_cache.update(vault=None, sig=None, reguli=(), vazut=0.0)
    vault._tree_cache.update(vault=None, commit=None, notes=None, files=None)
    vault._deriv.update(vault=None, commit=None, proiecte=None, familii=None, tabele={}, schimbari=None, nume=None, nume_sig=None)
    vault._corp_cache.update(vault=None, commit=None, fisiere={})
    vault._manifest_cache.update(vault=None, sig=None, meta=None, disc=None, existente=None, verificat=0.0)
    vault._filtrat_cache.update(cheie=None, lista=None)
    vault._editii_cache.update(vault=None, sig=None, date=None, vechi=None)


# =============================================================== functii pure

class Pure(Test):

    def test_frontmatter_inline_bloc_si_valori_goale(self):
        fm = vault._frontmatter('---\nstatus: pregatire\nfamilii:\n  - fam-a\n  - "fam-b"\nx: [fam-c, fam-d]\n---\n# T\nstatus: nu\n')
        self.assertEqual(fm['status'], 'pregatire')
        self.assertEqual(fm['familii'], ['fam-a', '"fam-b"'])
        self.assertEqual(vault._lista_familii(fm['familii']), ['fam-a', 'fam-b'])
        self.assertEqual(vault._lista_familii(fm['x']), ['fam-c', 'fam-d'])
        self.assertEqual(vault._frontmatter('fara frontmatter\n'), {})
        self.assertEqual(vault._frontmatter('---\nstatus: x\n'), {'status': 'x'}, 'fara inchidere: ce s-a citit ramane')

    def test_scalar_si_lista_familii_curata_valorile(self):
        for brut, asteptat in (('', None), ('none', None), ('null', None), ('~', None), ('"abc"', 'abc'), ("'a b'", 'a b'), ('x', 'x')):
            self.assertEqual(vault._scalar(brut), asteptat, brut)
        self.assertIsNone(vault._scalar(None))
        self.assertEqual(vault._lista_familii('[a-b, "c-d", a-b, ../x, Mare, ]'), ['a-b', 'c-d'], 'doar sluguri valide, fara dubluri')
        self.assertEqual(vault._lista_familii('abc-1'), ['abc-1'])
        self.assertEqual(vault._lista_familii(''), [])
        self.assertEqual(vault._lista_familii(None), [])

    def test_tabel_cu_sectiuni_pipe_scapat_si_randuri_stricate(self):
        text = ('> **Ediția-sursă:** M 1, DOC (`h`) — explicatie\n\n| A | B | C |\n|---|---|---|\n| x1 | a \\| b | c |\n'
                '| x2 | doar doua |\n| x3 | 1 | 2 | 3 | 4 |\n\ntext\n\n| P | Q |\n|---|---|\n| y1 | z |\n')
        editie, randuri, inghetat = vault._parseaza_tabel(text)
        self.assertEqual(editie, 'M 1, DOC (h)')
        self.assertFalse(inghetat)
        self.assertEqual([(r[0], r[2]) for r in randuri], [
            (5, ['x1', 'a | b', 'c']), (6, ['x2', 'doar doua', '']), (7, ['x3', '1', '2 | 3 | 4']), (13, ['y1', 'z'])])
        self.assertEqual(randuri[0][1], ('A', 'B', 'C'))
        self.assertEqual(randuri[3][1], ('P', 'Q'), 'fiecare sectiune cu antetul ei')

    def test_randul_stie_sectiunea_h2_fara_numarul_din_titlu(self):
        text = ('| A | B |\n|---|---|\n| x0 | fara H2 |\n\n## Faults (694)\n\n| A | B |\n|---|---|\n| x1 | a |\n\n### Sub (3)\n\n| x2 | b |\n'
                '\n##Fara spatiu\n| x3 | c |\n\n## Safety messages\n\n| x4 | d |\n')
        randuri = vault._parseaza_tabel(text)[1]
        self.assertEqual([(r[2][0], r[4]) for r in randuri],
                         [('x0', None), ('x1', 'Faults'), ('x2', 'Faults'), ('x3', 'Faults'), ('x4', 'Safety messages')],
                         '`###` si `##Fara spatiu` nu schimba sectiunea; numarul din paranteza cade')

    def test_editia_cade_pe_sursa_pentru_tabelele_din_ledger(self):
        self.assertEqual(vault._editie(FAULTS_X2.split('\n')), '3AUA0000085967 Rev Y, firmware 3.4x+')
        self.assertIsNone(vault._editie(['# fara', 'nimic']))

    def test_inghetat_fraza_cu_si_fara_diacritice_majuscule_marcaj_si_rupta_pe_randuri(self):
        for antet in ('> **Tabelul nu se mai întreține**', '> tabelul NU SE MAI INTRETINE', '> Nu se `mai` întreține.', '> nu se\n> mai întreține',
                      '> Nu Se Mai Întreține', '> ' + unicodedata.normalize('NFD', 'nu se mai întreține')):
            with self.subTest(antet=antet):
                self.assertTrue(vault._inghetat(('# T\n' + antet + '\n\n| A |\n|---|\n| x |').split('\n')))
        for antet in ('> Tabelul se intretine', '> nu se mai', '', '> **Sursa:** 3AUA Rev Y'):
            with self.subTest(antet=antet):
                self.assertFalse(vault._inghetat(('# T\n' + antet + '\n\n| A |\n|---|\n| x |').split('\n')))
        self.assertFalse(vault._inghetat(['# T', '', '| A |', '|---|', '| nu se mai intretine |']), 'doar antetul conteaza, nu celulele')

    def test_chei_cod_intreg_si_pe_parti(self):
        self.assertEqual(vault._chei_cod('F07801'), ('f07801',))
        self.assertEqual(vault._chei_cod('0x2C01 / 11265'), ('0x2c01/11265', '0x2c01', '11265'))
        self.assertEqual(set(vault._chei_cod('1.7')), {'1.7', '01.07', '01.7', '1.07'}, 'ABB: zerourile pierdute de tabel')
        self.assertEqual(set(vault._chei_cod('99.3')), {'99.3', '99.03'})
        self.assertEqual(set(vault._chei_cod('14-01')), {'14-01'}, 'doar grup.index cu punct')

    def test_cod_intreg_nu_e_parte_din_alt_cod(self):
        def are(text, q):
            low = text.lower().encode()
            return vault._cod_intreg(low, low.find(q.lower().encode()), len(q))
        self.assertTrue(are('vezi F07801.', 'F07801'))
        self.assertTrue(are('`p0640`', 'p0640'))
        self.assertTrue(are('F07801/F07802', 'F07801'))
        self.assertFalse(are('F078010', 'F07801'))
        self.assertFalse(are('xF07801', 'F07801'))
        self.assertFalse(are('F07801_2', 'F07801'))
        self.assertFalse(are('101.07', '01.07'))
        self.assertFalse(are('01.071', '01.07'))
        self.assertFalse(are('1.01.07', '01.07'))
        self.assertFalse(are('01.07.1', '01.07'))

    def test_fragmentul_are_cel_mult_200_de_caractere_si_pastreaza_potrivirea(self):
        data = (b'scurt cod F07801 aici\n' + b'a ' * 300 + b'F07801 ' + b'b ' * 300 + b'\nultima\n')
        scurt = vault._fragment(data, data.find(b'F07801'))
        self.assertEqual(scurt, 'scurt cod F07801 aici')
        lung = vault._fragment(data, data.rfind(b'F07801'))
        self.assertLessEqual(len(lung), 200)
        self.assertIn('F07801', lung)
        self.assertTrue(lung.startswith('…') and lung.endswith('…'))

    def test_unirea_listei_recent(self):
        def e(cale, la, **x):
            return {'path': cale, 'title': x.get('title', cale), 'page': None, 'pages': None, 'at': la}
        tinute = [e('a', '2026-01-02T00:00:00.000Z', title='vechi'), e('b', '2026-01-01T00:00:00.000Z')]
        primite = [e('a', '2026-01-03T00:00:00.000Z', title='nou'), e('b', '2025-12-31T00:00:00.000Z', title='mai vechi'), e('c', '2026-01-01T00:00:00.000Z')]
        unit = vault._uneste_recent(tinute, primite)
        self.assertEqual([x['path'] for x in unit], ['a', 'b', 'c'])
        self.assertEqual([x['title'] for x in unit], ['nou', 'b', 'c'], 'o intrare mai veche nu o inlocuieste pe cea tinuta')
        self.assertEqual(vault._uneste_recent(unit, primite), unit, 'aceeasi lista a doua oara: aceeasi stare')
        multe = [e('p%02d' % i, '2026-01-%02dT00:00:00.000Z' % (i + 1)) for i in range(25)]
        taiat = vault._uneste_recent([], multe)
        self.assertEqual(len(taiat), 20)
        self.assertEqual(taiat[0]['path'], 'p24')
        self.assertEqual(taiat[-1]['path'], 'p05')

    def test_data_iso(self):
        self.assertEqual(vault._iso_text(vault._iso_utc('2026-12-07T10:20:30.123Z')), '2026-12-07T10:20:30.123Z')
        self.assertEqual(vault._iso_text(vault._iso_utc('2026-12-07T12:20:30+02:00')), '2026-12-07T10:20:30.000Z')
        self.assertEqual(vault._iso_text(vault._iso_utc('2026-12-07T10:20:30')), '2026-12-07T10:20:30.000Z', 'fara fus: UTC')
        for rau in ('azi', '', None, 5, '1999-01-01T00:00:00Z', '2026-13-01T00:00:00Z'):
            with self.assertRaises(ValueError, msg=repr(rau)):
                vault._iso_utc(rau)


# =============================================================== rutele

class CuOglinda(CuAplicatia):

    def setUp(self):
        super().setUp()
        self.patch(self.app_module, 'RATE_LIMIT', 100000)
        self.acum = int(time.time())
        self.radacina = self.dir_temp()
        self.vault, self.insync = oglinda_de_proba(self.radacina, self.acum)
        self.seteaza_oglinda(self.vault)
        self.refresh = mock.Mock()
        self.patch(vault, '_maybe_refresh_vault', self.refresh)

    def seteaza_oglinda(self, cale):
        from utils import set_app_setting
        set_app_setting('obsidian_vault_path', cale)
        reseteaza_cache()

    def get(self, cale, token=DEVICE, **kw):
        h = self.bearer(token) if token else {}
        r = self.client.get(cale, headers=h, **kw)
        r.get_data()
        r.close()
        return r

    def put(self, cale, corp, token=DEVICE):
        h = self.bearer(token) if token else {}
        return self.client.put(cale, json=corp, headers=h)

    def comite_nou(self, rel, continut, mesaj='nou'):
        scrie(self.vault, rel, continut)
        comite(self.vault, mesaj, self.acum, rel)


class Acasa(CuOglinda):

    def test_forma_raspunsului_pentru_sesiune_cu_tot(self):
        self.assertEqual(self.login().status_code, 200)
        r = self.client.get('/api/vault/home')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        d = r.get_json()
        self.assertEqual(set(d), {'commit', 'projects', 'families', 'changes', 'changes_available'})
        self.assertRegex(d['commit'], r'^[0-9a-f]{40}$')
        self.assertEqual([p['path'] for p in d['projects']], [
            'wiki/job/projects/acme/2025-service-pompa/README.md', 'wiki/job/projects/acme/2026-pif-linie/README.md',
            'wiki/job/projects/globex/2026-retrofit/README.md', 'wiki/job/projects/zeta-secret/2026-privat/README.md'])
        self.assertEqual([f['family'] for f in d['families']], ['demo-drive-x1', 'demo-drive-x2', 'demo-drive-y2', 'demo-secret'])
        self.assertTrue(d['changes_available'])

    def test_proiectele_cu_toate_formele_de_frontmatter(self):
        proiecte = {p['slug']: p for p in self.get('/api/vault/home', token=FULL).get_json()['projects']}
        self.assertEqual(proiecte['2026-pif-linie'], {
            'path': 'wiki/job/projects/acme/2026-pif-linie/README.md', 'title': 'PIF linie Acme', 'client': 'acme',
            'slug': '2026-pif-linie', 'status': 'pregatire', 'families': ['demo-drive-x1', 'demo-drive-y2'],
            'dashboard_id': '11111111-2222-3333-4444-555555555555'})
        self.assertEqual(proiecte['2025-service-pompa']['families'], ['demo-drive-x2', 'demo-drive-x1'], 'forma bloc, cu ghilimele')
        self.assertIsNone(proiecte['2025-service-pompa']['dashboard_id'], '`none` nu e un id')
        self.assertEqual(proiecte['2025-service-pompa']['status'], 'finalizat')
        globex = proiecte['2026-retrofit']
        self.assertEqual((globex['client'], globex['status'], globex['dashboard_id'], globex['families']),
                         ('globex', 'pregatire', 'id-vechi_01', ['demo-drive-x1']), 'ghilimele simple si duble')
        self.assertEqual(globex['title'], '2026-retrofit', 'fara heading, titlul cade pe numele dosarului')
        self.assertEqual(sum(1 for p in proiecte.values() if p['status'] == 'pregatire'), 3)

    def test_familiile_cu_numaratori(self):
        fam = {f['family']: f for f in self.get('/api/vault/home', token=FULL).get_json()['families']}
        self.assertEqual(fam['demo-drive-x1'], {
            'family': 'demo-drive-x1', 'title': 'Demo Drive X1', 'notes': 7, 'projects': 4, 'manuals': 2,
            'has_faults': True, 'has_parameters': True})
        self.assertEqual(fam['demo-drive-x2'], {'family': 'demo-drive-x2', 'title': None, 'notes': 2, 'projects': 1, 'manuals': 0,
                                                'has_faults': True, 'has_parameters': False})
        self.assertEqual(fam['demo-drive-y2'], {'family': 'demo-drive-y2', 'title': None, 'notes': 1, 'projects': 1, 'manuals': 1,
                                                'has_faults': False, 'has_parameters': False})
        for tema in vault.TEME_JOB:
            self.assertNotIn(tema, fam)
        self.assertNotIn('index', fam, 'un fisier direct in wiki/job nu e familie')

    def test_dispozitivul_nu_vede_proiectul_familia_si_manualele_excluse(self):
        d = self.get('/api/vault/home').get_json()
        self.assertEqual([p['client'] for p in d['projects']], ['acme', 'acme', 'globex'])
        self.assertEqual([f['family'] for f in d['families']], ['demo-drive-x1', 'demo-drive-x2', 'demo-drive-y2'])
        x1 = next(f for f in d['families'] if f['family'] == 'demo-drive-x1')
        self.assertEqual((x1['projects'], x1['manuals'], x1['notes']), (3, 2, 7), 'proiectul exclus nu se numara')
        text = json.dumps(d)
        self.assertNotIn('zeta-secret', text)
        self.assertNotIn('demo-secret', text)

    def test_fara_token_401_si_eroare_fara_vault(self):
        self.assertEqual(self.get('/api/vault/home', token=None).status_code, 401)
        from utils import set_app_setting
        set_app_setting('obsidian_vault_path', '')
        reseteaza_cache()
        r = self.get('/api/vault/home')
        self.assertEqual((r.status_code, r.get_json()['code']), (400, 'vault_neconfigurat'))
        self.assertIn('error', r.get_json())

    def test_nou_in_vault_dupa_git(self):
        d = self.get('/api/vault/home', token=FULL).get_json()
        self.assertTrue(d['changes_available'])
        self.assertEqual(d['changes'], [
            {'path': 'notes/atomic/n2.md', 'title': 'Atomic 2', 'kind': 'added', 'at': iso(self.acum - 1 * ZI)},
            {'path': 'wiki/job/demo-drive-x1/nou.md', 'title': 'Nota noua', 'kind': 'added', 'at': iso(self.acum - 2 * ZI)},
            {'path': 'wiki/job/demo-drive-x1/commissioning.md', 'title': 'Demo Drive X1 — Commissioning', 'kind': 'modified',
             'at': iso(self.acum - 5 * ZI)}], 'fara references/, fara non-.md, fara comitul de baza (60 de zile), o cale o singura data')

    def test_nou_in_vault_nu_arata_cai_excluse_dispozitivului(self):
        self.comite_nou('wiki/job/demo-secret/nou-secret.md', '# Secret nou\n')
        self.assertIn('wiki/job/demo-secret/nou-secret.md', [c['path'] for c in self.get('/api/vault/home', token=FULL).get_json()['changes']])
        self.seteaza_oglinda(self.vault)
        self.assertNotIn('demo-secret', json.dumps(self.get('/api/vault/home').get_json()['changes']))

    def test_nou_in_vault_cel_mult_20(self):
        for i in range(25):
            scrie(self.vault, 'wiki/personal/mult-%02d.md' % i, '# Mult %d\n' % i)
        git(self.vault, 'add', '--', 'wiki/personal')
        git(self.vault, 'commit', '-q', '-m', 'multe', la=self.acum)
        self.seteaza_oglinda(self.vault)
        ch = self.get('/api/vault/home', token=FULL).get_json()['changes']
        self.assertEqual(len(ch), 20)
        self.assertEqual({c['at'] for c in ch}, {iso(self.acum)})

    def _clona(self, adancime):
        clona = os.path.join(self.radacina, 'clona%d' % adancime)
        subprocess.run(['git', 'clone', '-q', '--depth', str(adancime), 'file://' + self.vault, clona], check=True, capture_output=True)
        os.symlink(self.insync, os.path.join(clona, 'raw'))
        self.seteaza_oglinda(clona)
        return clona

    def test_oglinda_superficiala_depth_1_nu_inventeaza_schimbari(self):
        # ca pe server: `fetch --depth 1`; comitul de la granita „adauga” tot vault-ul
        self._clona(1)
        d = self.get('/api/vault/home', token=FULL).get_json()
        self.assertEqual(d['changes'], [])
        self.assertFalse(d['changes_available'])
        self.assertEqual(len(d['families']), 4, 'restul paginii merge')

    def test_oglinda_superficiala_mai_adanca_sare_doar_comitul_de_granita(self):
        self._clona(3)           # ramane: nota atomica (-1 z), modificarea notei noi (-2 z), granita = modificarea din -5 z
        d = self.get('/api/vault/home', token=FULL).get_json()
        self.assertTrue(d['changes_available'])
        self.assertEqual([(c['path'], c['kind']) for c in d['changes']],
                         [('notes/atomic/n2.md', 'added'), ('wiki/job/demo-drive-x1/nou.md', 'modified')])

    def test_lista_nou_se_reface_cand_se_schimba_HEAD(self):
        self.get('/api/vault/home', token=FULL)
        self.comite_nou('notes/atomic/n3.md', '# Atomic 3\n')
        ch = self.get('/api/vault/home', token=FULL).get_json()['changes']
        self.assertEqual(ch[0]['path'], 'notes/atomic/n3.md')


class NumeFamilii(CuOglinda):

    def titluri(self, token=DEVICE):
        return {f['family']: f['title'] for f in self.get('/api/vault/home', token=token).get_json()['families']}

    def test_numele_din_fisier_taiat_si_cu_null_unde_nu_e_valid(self):
        t = self.titluri(token=FULL)
        self.assertEqual(t, {'demo-drive-x1': 'Demo Drive X1', 'demo-drive-x2': None, 'demo-drive-y2': None, 'demo-secret': 'Secret'})
        self.assertEqual(self.get('/api/vault/family', query_string={'family': 'demo-drive-x1'}).get_json()['title'], 'Demo Drive X1')
        self.assertIsNone(self.get('/api/vault/family', query_string={'family': 'demo-drive-x2'}).get_json()['title'], '81 de caractere: null')
        self.assertIsNone(self.get('/api/vault/family', query_string={'family': 'demo-drive-y2'}).get_json()['title'], 'doar spatii: null')

    def test_slug_absent_din_fisier(self):
        self.comite_nou('references/data/familii.json', json.dumps({'altceva': 'X'}))
        self.assertEqual(set(self.titluri().values()), {None})

    def test_fisier_lipsa(self):
        git(self.vault, 'rm', '-q', '--', 'references/data/familii.json')
        git(self.vault, 'commit', '-q', '-m', 'scoate', la=self.acum)
        self.assertEqual(set(self.titluri().values()), {None})
        r = self.get('/api/vault/family', query_string={'family': 'demo-drive-x1'})
        self.assertEqual((r.status_code, r.get_json()['title']), (200, None))

    def test_json_stricat_sau_nu_e_obiect(self):
        for continut in ('{nu e json', '["demo-drive-x1"]', '"text"', ''):
            with self.subTest(continut=continut):
                self.comite_nou('references/data/familii.json', continut)
                with self.assertLogs('pif_dashboard', 'WARNING') if continut in ('{nu e json', '') else self.subTest('fara log'):
                    t = self.titluri()
                self.assertEqual(set(t.values()), {None})
                self.assertEqual(self.get('/api/vault/family', query_string={'family': 'demo-drive-x1'}).status_code, 200)

    def test_fisierul_recitit_cand_se_schimba_HEAD(self):
        self.titluri()
        self.comite_nou('references/data/familii.json', json.dumps({'demo-drive-x1': 'Alt nume'}))
        self.assertEqual(self.titluri()['demo-drive-x1'], 'Alt nume')

    def test_dispozitivul_nu_citeste_fisierul_dar_sesiunea_si_masina_da(self):
        cale = '/vault-file/references/data/familii.json'
        self.assertEqual(self.get(cale).status_code, 403)
        self.assertEqual(self.get(cale, token=FULL).status_code, 200)
        self.assertNotIn('references/data/familii.json', [f['path'] for f in self.get('/api/vault/tree').get_json()['files']])
        self.assertIn('references/data/familii.json', [f['path'] for f in self.get('/api/vault/tree', token=FULL).get_json()['files']])


class IstoricOglinda(CuOglinda):
    """`obsidian._fetch_vault`: oglinda adusa cu istoric de 45 de zile, ca „nou in vault” sa mearga si pe server (unde era `--depth 1`)."""

    def setUp(self):
        super().setUp()
        self.patch(obsidian, '_istoric_amanat_pana', 0.0)       # amanarea e a procesului: un test nu o lasa celorlalte
        self.origin = os.path.join(self.radacina, 'origin')
        os.makedirs(self.origin)
        git(self.origin, 'init', '-q', '-b', 'main')
        self.cm = {}
        for nume, zile, rel, text in (('baza', 60, 'wiki/job/demo-drive-x1/commissioning.md', '# C\n'),
                                      ('vechi', 40, 'wiki/job/demo-drive-x1/vechi.md', '# Vechi\n'),
                                      ('nou', 10, 'wiki/job/demo-drive-x1/nou.md', '# Nou\n')):
            scrie(self.origin, rel, text)
            comite(self.origin, nume, self.acum - zile * ZI, rel)
        self.mirror = os.path.join(self.radacina, 'mirror')
        subprocess.run(['git', 'clone', '-q', '--depth', '1', 'file://' + self.origin, self.mirror], check=True, capture_output=True)

    def numar(self):
        return int(git(self.mirror, 'rev-list', '--count', 'origin/main'))

    def sincronizeaza(self):
        rc, out, err = obsidian._fetch_vault('main', self.mirror)
        self.assertEqual(rc, 0, err)
        git(self.mirror, 'reset', '-q', '--hard', 'origin/main')

    def test_git_are_optiunea(self):
        r = subprocess.run(['git', 'fetch', '-h'], capture_output=True, text=True)
        self.assertIn('shallow-since', r.stdout + r.stderr)   # `git fetch -h` o scrie `--[no-]shallow-since`

    def test_oglinda_adancimii_1_se_adanceste_singura_si_home_are_schimbari(self):
        self.assertEqual(self.numar(), 1, 'clone --depth 1: un singur comit')
        scrie(self.origin, 'wiki/job/demo-drive-x1/nou.md', '# Nou\nmai mult\n')
        comite(self.origin, 'modifica', self.acum - 2 * ZI, 'wiki/job/demo-drive-x1/nou.md')
        self.sincronizeaza()
        self.assertEqual(self.numar(), 3, 'comitul de acum 40 de zile (granita) + 10 zile + 2 zile; cel de 60 de zile nu')
        self.seteaza_oglinda(self.mirror)
        d = self.get('/api/vault/home', token=FULL).get_json()
        self.assertTrue(d['changes_available'])
        self.assertEqual([(c['path'], c['kind'], c['at']) for c in d['changes']],
                         [('wiki/job/demo-drive-x1/nou.md', 'added', iso(self.acum - 2 * ZI))])

    def test_cade_pe_depth_1_cand_shallow_since_pica_simulat(self):
        scrie(self.origin, 'wiki/job/demo-drive-x1/nou.md', '# Nou\nmai mult\n')
        comite(self.origin, 'modifica', self.acum - 2 * ZI, 'wiki/job/demo-drive-x1/nou.md')
        real = obsidian._git
        apeluri = []

        def pica(args, cwd=None, timeout=90):
            apeluri.append(list(args))
            if any(a.startswith('--shallow-since') for a in args):
                return 128, '', 'fatal: no commits selected for shallow requests'
            return real(args, cwd=cwd, timeout=timeout)
        with mock.patch.object(obsidian, '_git', pica), self.assertLogs('pif_dashboard', 'WARNING') as jurnal:
            self.sincronizeaza()
        self.assertTrue(apeluri[0][1].startswith('--shallow-since='), 'intai istoricul')
        self.assertEqual(apeluri[1][:3], ['fetch', '--depth', '1'], 'apoi ca inainte')
        self.assertIn('no commits selected', '\n'.join(jurnal.output))
        self.assertEqual(git(self.mirror, 'rev-parse', 'origin/main'), git(self.origin, 'rev-parse', 'HEAD'), 'oglinda ramane la zi')
        self.assertEqual(self.numar(), 1)
        with open(os.path.join(self.mirror, 'wiki/job/demo-drive-x1/nou.md'), encoding='utf-8') as fh:
            self.assertEqual(fh.read(), '# Nou\nmai mult\n')

    def test_cade_pe_depth_1_si_cand_git_refuza_pe_bune_vault_fara_comituri_in_fereastra(self):
        scrie(self.origin, 'wiki/job/demo-drive-x1/vechi.md', '# Vechi 2\n')
        # un origin in care nu mai e niciun comit in ultimele 45 de zile: sterg ce era recent si pun un comit vechi
        git(self.origin, 'reset', '-q', '--hard', 'HEAD~1')
        scrie(self.origin, 'wiki/job/demo-drive-x1/vechi.md', '# Vechi 2\n')
        comite(self.origin, 'altul vechi', self.acum - 50 * ZI, 'wiki/job/demo-drive-x1/vechi.md')
        with self.assertLogs('pif_dashboard', 'WARNING') as jurnal:
            rc, out, err = obsidian._fetch_vault('main', self.mirror)
        self.assertIn('--shallow-since', '\n'.join(jurnal.output))
        self.assertEqual(rc, 0, err)
        self.assertEqual(git(self.mirror, 'rev-parse', 'origin/main'), git(self.origin, 'rev-parse', 'HEAD'))

    def _urmareste(self, pica_istoric):
        """`_git` care numara chemarile; `pica_istoric(args)` -> o exceptie de ridicat la `--shallow-since`, sau None (merge pe bune)."""
        real = obsidian._git
        apeluri = []

        def git_(args, cwd=None, timeout=90):
            apeluri.append(list(args))
            if any(a.startswith('--shallow-since') for a in args):
                exc = pica_istoric(args)
                if exc is not None:
                    raise exc
            return real(args, cwd=cwd, timeout=timeout)
        self.patch(obsidian, '_git', git_)
        return apeluri

    def test_timeout_la_fetch_ul_cu_istoric_cade_pe_depth_1_si_amana_istoricul(self):
        scrie(self.origin, 'wiki/job/demo-drive-x1/nou.md', '# Nou\nmai mult\n')
        comite(self.origin, 'modifica', self.acum - 2 * ZI, 'wiki/job/demo-drive-x1/nou.md')
        apeluri = self._urmareste(lambda args: subprocess.TimeoutExpired('git', 90))
        with self.assertLogs('pif_dashboard', 'WARNING') as jurnal:
            rc, out, err = obsidian._fetch_vault('main', self.mirror)
        self.assertEqual(rc, 0, err)
        self.assertEqual([a[1] for a in apeluri][1:], ['--depth'], 'a doua chemare e `--depth 1`')
        self.assertTrue(apeluri[0][1].startswith('--shallow-since='))
        self.assertIn('TimeoutExpired', '\n'.join(jurnal.output))
        git(self.mirror, 'reset', '-q', '--hard', 'origin/main')
        self.assertEqual(git(self.mirror, 'rev-parse', 'HEAD'), git(self.origin, 'rev-parse', 'HEAD'), 'oglinda ramane la zi')

    def test_oserror_la_pornirea_lui_git_cade_la_fel(self):
        apeluri = self._urmareste(lambda args: OSError('nu pornește'))
        rc, out, err = obsidian._fetch_vault('main', self.mirror)
        self.assertEqual(rc, 0, err)
        self.assertEqual(len(apeluri), 2)

    def test_dupa_un_esec_nu_se_mai_incearca_istoricul_pana_expira_amanarea(self):
        ceas = [1000.0]
        self.patch(obsidian.time, 'monotonic', lambda: ceas[0])
        pica = [True]
        apeluri = self._urmareste(lambda args: subprocess.TimeoutExpired('git', 90) if pica[0] else None)
        cu_istoric = lambda: sum(1 for a in apeluri if a[1].startswith('--shallow-since'))
        with self.assertLogs('pif_dashboard', 'WARNING'):
            obsidian._fetch_vault('main', self.mirror)
        self.assertEqual(cu_istoric(), 1)
        ceas[0] += obsidian.VAULT_HISTORY_RETRY_S - 1
        n = len(apeluri)
        rc, _, _ = obsidian._fetch_vault('main', self.mirror)
        self.assertEqual((rc, cu_istoric(), len(apeluri) - n), (0, 1, 1), 'in amanare: doar `--depth 1`, fara `--shallow-since`')
        pica[0] = False
        ceas[0] += 2                                        # amanarea a expirat
        rc, _, err = obsidian._fetch_vault('main', self.mirror)
        self.assertEqual((rc, cu_istoric()), (0, 2), err)
        self.assertEqual(obsidian._istoric_amanat_pana, 0.0, 'un succes sterge amanarea')
        ceas[0] += 1
        obsidian._fetch_vault('main', self.mirror)
        self.assertEqual(cu_istoric(), 3, 'dupa succes se incearca de fiecare data')
        git(self.mirror, 'reset', '-q', '--hard', 'origin/main')
        self.assertEqual(self.numar(), 2, 'istoricul s-a adus cand a fost incercat din nou: comitul de 40 de zile (granita) si cel de 10 zile')

    def test_trei_fetch_uri_si_nicio_adancime_1_in_afara_de_cadere(self):
        import inspect
        sursa = inspect.getsource(obsidian)
        self.assertEqual(sursa.count("_fetch_vault("), 4, 'definitia si cele trei locuri de fetch')
        self.assertEqual(sursa.count("['fetch'"), 2, 'doar in `_fetch_vault`: istoricul si caderea pe --depth 1')

    def test_actualizarea_la_acces_foloseste_istoricul_si_apoi_reset(self):
        apeluri = []
        self.patch(obsidian, '_git', lambda args, cwd=None, timeout=90: (apeluri.append(list(args)) or (0, '', '')))
        fh = os.path.join(self.mirror, '.git', 'FETCH_HEAD')
        if os.path.exists(fh):
            os.remove(fh)                                  # clone-ul nu are FETCH_HEAD: primul acces face fetch-ul
        obsidian._maybe_refresh_vault(self.mirror)
        for _ in range(100):
            if not obsidian._vault_refreshing:
                break
            time.sleep(0.05)
        self.assertTrue(apeluri[0][1].startswith('--shallow-since='), apeluri)
        self.assertEqual(apeluri[1][:2], ['reset', '--hard'])


class Familie(CuOglinda):

    def test_forma_raspunsului(self):
        r = self.get('/api/vault/family', token=FULL, query_string={'family': 'demo-drive-x1'})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        d = r.get_json()
        self.assertEqual(set(d), {'family', 'title', 'notes', 'projects', 'manuals', 'tables'})
        self.assertEqual((d['family'], d['title']), ('demo-drive-x1', 'Demo Drive X1'))
        self.assertEqual([n['role'] for n in d['notes']], ['cases/caz-1', 'commissioning', 'fault-codes', 'hardware', 'index', 'nou',
                                                           'parameters'])
        n = d['notes'][1]
        self.assertEqual(set(n), {'path', 'title', 'role', 'mtime'})
        self.assertEqual((n['path'], n['title']), ('wiki/job/demo-drive-x1/commissioning.md', 'Demo Drive X1 — Commissioning'))
        self.assertIsInstance(n['mtime'], float)
        self.assertEqual([p['slug'] for p in d['projects']], ['2025-service-pompa', '2026-pif-linie', '2026-retrofit', '2026-privat'])
        self.assertEqual(d['manuals'], [
            {'path': 'raw/demo-drive-x1/manual-a.pdf', 'name': 'manual-a.pdf', 'ext': 'pdf', 'size': len(RAW['demo-drive-x1/manual-a.pdf']),
             'pages': 14, 'doc': 'DOC-A', 'rev': 'B'},
            {'path': 'raw/demo-drive-x1/sub/manual-b.pdf', 'name': 'manual-b.pdf', 'ext': 'pdf',
             'size': len(RAW['demo-drive-x1/sub/manual-b.pdf']), 'pages': None, 'doc': None, 'rev': None}])
        ed = 'DEMO X1 List Manual 01/2020, DOC-123, FW 1.0 (abcd1234)'
        self.assertEqual(d['tables'], {'faults': {'path': 'wiki/job/demo-drive-x1/fault-codes.md', 'edition': ed, 'stale': False, 'rows': 5},
                                       'parameters': {'path': 'wiki/job/demo-drive-x1/parameters.md', 'edition': ed, 'stale': True, 'rows': 4}})

    def test_familie_fara_tabele_si_cu_editie_din_sursa(self):
        d = self.get('/api/vault/family', query_string={'family': 'demo-drive-y2'}).get_json()
        self.assertEqual(d['tables'], {'faults': None, 'parameters': None})
        self.assertIsNone(d['title'])
        x2 = self.get('/api/vault/family', query_string={'family': 'demo-drive-x2'}).get_json()
        self.assertEqual(x2['tables']['faults']['edition'], '3AUA0000085967 Rev Y, firmware 3.4x+')
        self.assertIsNone(x2['tables']['parameters'])

    def test_validari(self):
        for q, status, cod in (({}, 400, 'lipseste_family'), ({'family': 'Mare Mare'}, 400, 'family_invalid'),
                               ({'family': '../x'}, 400, 'family_invalid'), ({'family': 'x'}, 400, 'family_invalid'),
                               ({'family': 'nu-exista-deloc'}, 404, 'nu_exista'), ({'family': 'meta'}, 404, 'nu_exista'),
                               ({'family': 'projects'}, 404, 'nu_exista')):
            with self.subTest(q=q):
                r = self.get('/api/vault/family', query_string=q)
                self.assertEqual((r.status_code, r.get_json()['code']), (status, cod))
                self.assertIn('error', r.get_json())
        self.assertEqual(self.get('/api/vault/family', token=None, query_string={'family': 'demo-drive-x1'}).status_code, 401)

    def test_familia_exclusa_403_dispozitivului_inainte_de_404(self):
        for fam in ('demo-secret',):
            r = self.get('/api/vault/family', query_string={'family': fam})
            self.assertEqual((r.status_code, r.get_json()['code']), (403, 'exclus'))
            self.assertEqual(self.get('/api/vault/family', token=FULL, query_string={'family': fam}).status_code, 200)
        self.assertEqual(self.login().status_code, 200)
        self.assertEqual(self.client.get('/api/vault/family', query_string={'family': 'demo-secret'}).status_code, 200)

    def test_dispozitivul_nu_vede_proiectul_exclus_in_familie(self):
        d = self.get('/api/vault/family', query_string={'family': 'demo-drive-x1'}).get_json()
        self.assertEqual([p['client'] for p in d['projects']], ['acme', 'acme', 'globex'])

    def test_tabelele_exclude_se_ascund_dispozitivului(self):
        scrie(self.vault, 'references/vault-exclude.txt', LISTA + 'wiki/job/demo-drive-x1/fault-codes.md\n')
        comite(self.vault, 'regula', self.acum, 'references/vault-exclude.txt')
        reseteaza_cache()
        d = self.get('/api/vault/family', query_string={'family': 'demo-drive-x1'}).get_json()
        self.assertIsNone(d['tables']['faults'])
        self.assertIsNotNone(d['tables']['parameters'])
        self.assertNotIn('fault-codes', [n['role'] for n in d['notes']])
        self.assertIsNotNone(self.get('/api/vault/family', token=FULL, query_string={'family': 'demo-drive-x1'}).get_json()['tables']['faults'])


class Cod(CuOglinda):

    def cod(self, familie='demo-drive-x1', q='F07801', token=DEVICE, **extra):
        return self.get('/api/vault/code', token=token, query_string={'family': familie, 'q': q, **extra})

    def test_forma_raspunsului_si_linia_din_fisier(self):
        r = self.cod(token=FULL)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        d = r.get_json()
        self.assertEqual(set(d), {'family', 'q', 'rows', 'mentions'})
        self.assertEqual((d['family'], d['q']), ('demo-drive-x1', 'F07801'))
        ed = 'DEMO X1 List Manual 01/2020, DOC-123, FW 1.0 (abcd1234)'
        self.assertEqual(d['rows'][0], {
            'table': 'faults', 'path': 'wiki/job/demo-drive-x1/fault-codes.md', 'line': linie_din(FAULTS_X1, '| F07801 |'), 'code': 'F07801',
            'columns': ['Cod', 'Nume', 'Cauză', 'Remediu', 'Pag.'],
            'cells': ['F07801', 'Drive: Motor overcurrent', 'limita prea mica, vezi | si r0052', 'verifica p0640', '11'], 'edition': ed,
            'stale': False})
        linii = FAULTS_X1.split('\n')
        self.assertTrue(linii[d['rows'][0]['line'] - 1].startswith('| F07801 |'), 'line = linia 1-based din fisier')

    def test_exact_inaintea_prefixului_si_cod_care_e_prefixul_altuia(self):
        d = self.cod().get_json()
        self.assertEqual([r['code'] for r in d['rows']], ['F07801', 'F078010'], 'F078010 incepe cu F07801: prefix, dupa exact')
        d = self.cod(q='F0780').get_json()
        self.assertEqual([r['code'] for r in d['rows']], ['F07800', 'F07801', 'F078010', 'F07802'], 'niciun exact: prefixele, in ordinea fisierului')

    def test_fara_majuscule_si_fara_spatii(self):
        for q in ('f07801', 'F078 01', '  f0 7801 '):
            with self.subTest(q=q):
                d = self.cod(q=q).get_json()
                self.assertEqual(d['rows'][0]['code'], 'F07801')
                self.assertEqual(d['q'], q.strip())

    def test_mentiunile_sunt_cod_intreg_si_fara_randurile_intoarse(self):
        d = self.cod(token=FULL).get_json()
        locuri = [(m['path'], m['line']) for m in d['mentions']]
        x1 = 'wiki/job/demo-drive-x1/'
        # notele familiei, notele altora, apoi tabelele (ale familiei, apoi ale altora); in fiecare grup dupa cale si linie
        self.assertEqual(locuri, [
            (x1 + 'cases/caz-1.md', 2),
            (x1 + 'commissioning.md', 3),
            (x1 + 'commissioning.md', 4),
            ('wiki/job/demo-secret/commissioning.md', 2),
            ('wiki/job/projects/zeta-secret/2026-privat/README.md', linie_din(NOTE['wiki/job/projects/zeta-secret/2026-privat/README.md'], 'F07801')),
            (x1 + 'fault-codes.md', linie_din(FAULTS_X1, '| F07802 |')),
            ('wiki/job/demo-drive-x2/fault-codes.md', linie_din(FAULTS_X2, '| F07801 |'))])
        self.assertNotIn((x1 + 'fault-codes.md', linie_din(FAULTS_X1, '| F07801 |')), locuri, 'randul intors la `rows` nu e si mentiune')
        self.assertNotIn((x1 + 'fault-codes.md', linie_din(FAULTS_X1, '| F078010 |')), locuri, 'F078010 nu e F07801')
        self.assertNotIn(x1 + 'hardware.md', {c for c, _ in locuri}, 'F078019 nu e F07801')
        for m in d['mentions']:
            self.assertEqual(set(m), {'path', 'line', 'snippet'})
            self.assertLessEqual(len(m['snippet']), 200)
            self.assertRegex(m['snippet'], r'(?i)f07801')

    def test_dispozitivul_nu_primeste_mentiuni_din_fisiere_excluse(self):
        plin = {m['path'] for m in self.cod(token=FULL).get_json()['mentions']}
        self.assertIn('wiki/job/demo-secret/commissioning.md', plin)
        self.assertIn('wiki/job/projects/zeta-secret/2026-privat/README.md', plin)
        vazut = {m['path'] for m in self.cod().get_json()['mentions']}
        self.assertNotIn('wiki/job/demo-secret/commissioning.md', vazut)
        self.assertNotIn('wiki/job/projects/zeta-secret/2026-privat/README.md', vazut)
        self.assertIn('wiki/job/demo-drive-x1/commissioning.md', vazut)

    def test_familie_exclusa_403_dispozitivului(self):
        r = self.cod(familie='demo-secret')
        self.assertEqual((r.status_code, r.get_json()['code']), (403, 'exclus'))
        self.assertEqual(self.cod(familie='demo-secret', token=FULL).status_code, 200)

    def test_tabel_exclus_nu_da_randuri_dispozitivului(self):
        scrie(self.vault, 'references/vault-exclude.txt', LISTA + 'wiki/job/demo-drive-x1/fault-codes.md\n')
        comite(self.vault, 'regula', self.acum, 'references/vault-exclude.txt')
        reseteaza_cache()
        self.assertEqual(self.cod().get_json()['rows'], [])
        self.assertEqual(len(self.cod(token=FULL).get_json()['rows']), 2)
        self.assertNotIn('wiki/job/demo-drive-x1/fault-codes.md', json.dumps(self.cod().get_json()['mentions']))

    def test_parametri_cu_punct_si_antetul_sectiunii(self):
        d = self.cod(q='01.07').get_json()
        self.assertEqual([r['code'] for r in d['rows']], ['01.07', '01.071'], '101.07 nu incepe cu 01.07')
        self.assertEqual(d['rows'][0]['table'], 'parameters')
        self.assertEqual(d['rows'][0]['columns'], ['Param', 'Descriere', 'Unit', 'Pag.'])
        self.assertEqual(d['rows'][0]['line'], linie_din(PARAMS_X1, '| 01.07 |'))
        self.assertEqual({m['path'] for m in d['mentions']}, {'wiki/job/demo-drive-x1/commissioning.md'},
                         '101.07, 01.071 si 1.01.07 nu sunt mentiuni ale lui 01.07')
        p = self.cod(q='p0640').get_json()
        self.assertEqual(p['rows'][0]['columns'], ['Param', 'Descriere', 'Default', 'Min', 'Max', 'Unit', 'Pag.'], 'antetul sectiunii B')
        self.assertEqual(len(p['rows'][0]['cells']), 7)

    def test_stale_pe_randuri_mosteneste_valoarea_tabelului(self):
        self.assertFalse(self.cod().get_json()['rows'][0]['stale'], 'tabel fara fraza')
        p = self.cod(q='p0640').get_json()['rows'][0]
        self.assertEqual((p['table'], p['stale']), ('parameters', True), 'antetul spune „nu se mai întreține”')
        self.assertFalse(self.cod(familie='demo-drive-x2').get_json()['rows'][0]['stale'], 'tabel compilat din ledger: fara fraza')
        tabel = '# P\n\n> TABELUL NU SE MAI INTRETINE (fara diacritice)\n\n| Param | Descriere | Pag. |\n|---|---|---|\n| p0001 | d | 1 |\n'
        self.comite_nou('wiki/job/demo-drive-y2/parameters.md', tabel)
        self.assertTrue(self.cod(familie='demo-drive-y2', q='p0001').get_json()['rows'][0]['stale'])
        f = self.get('/api/vault/family', query_string={'family': 'demo-drive-y2'}).get_json()
        self.assertEqual((f['tables']['parameters']['stale'], f['tables']['faults']), (True, None))
        self.comite_nou('wiki/job/demo-drive-y2/parameters.md', tabel.replace('NU SE MAI', 'SE'))
        self.assertFalse(self.cod(familie='demo-drive-y2', q='p0001').get_json()['rows'][0]['stale'], 'fraza scoasa din antet: false')

    def test_parametrii_abb_se_gasesc_si_cu_zero_in_fata(self):
        tabel = ('# P\n\n| Param | Descriere | Pag. |\n|---|---|---|\n| 1.1 | Motor speed used | 1 |\n| 1.7 | Motor current | 2 |\n'
                 '| 1.10 | Motor torque | 3 |\n| 99.3 | Motor type | 4 |\n')
        self.comite_nou('wiki/job/demo-drive-y2/parameters.md', tabel)
        reseteaza_cache()
        coduri = lambda q: [r['code'] for r in self.cod(familie='demo-drive-y2', q=q).get_json()['rows']]
        self.assertEqual(coduri('01.07'), ['1.7'])
        self.assertEqual(coduri('1.7'), ['1.7'])
        self.assertEqual(coduri('1.07'), ['1.7'])
        self.assertEqual(coduri('01.10'), ['1.10'])
        self.assertEqual(coduri('01.1'), ['1.1', '1.10'], 'exact (01.01) inaintea prefixului (01.10)')
        self.assertEqual(coduri('99.03'), ['99.3'])
        self.assertEqual(coduri('01.7'), ['1.7'])

    def test_cod_cu_doua_forme_si_cod_inexistent(self):
        self.assertEqual(self.cod(q='11265').get_json()['rows'][0]['code'], '0x2C01 / 11265')
        self.assertEqual(self.cod(q='0x2c01').get_json()['rows'][0]['code'], '0x2C01 / 11265')
        d = self.cod(q='zzzz9').get_json()
        self.assertEqual((d['rows'], d['mentions']), ([], []))
        self.assertEqual(self.cod(familie='demo-drive-y2', q='F07801').get_json()['rows'], [], 'familie fara tabele: gol, nu eroare')

    def test_cel_mult_20_de_randuri(self):
        tabel = ''.join('| p%04d | d | 1 |\n' % i for i in range(30))
        self.comite_nou('wiki/job/demo-drive-y2/parameters.md', '# P\n\n| Param | Descriere | Pag. |\n|---|---|---|\n' + tabel)
        reseteaza_cache()
        d = self.cod(familie='demo-drive-y2', q='p00').get_json()
        self.assertEqual(len(d['rows']), 20)
        self.assertEqual(d['rows'][0]['code'], 'p0000')

    def test_cel_mult_10_mentiuni(self):
        for i in range(12):
            scrie(self.vault, 'wiki/job/demo-drive-y2/n%02d.md' % i, '# N\nvezi F07801 aici\n')
        git(self.vault, 'add', '--', 'wiki/job/demo-drive-y2')
        git(self.vault, 'commit', '-q', '-m', 'multe', la=self.acum)
        reseteaza_cache()
        d = self.cod(token=FULL).get_json()
        self.assertEqual(len(d['mentions']), 10)

    def test_validari(self):
        for q, status, cod in (({'q': 'F07801'}, 400, 'lipseste_family'), ({'family': 'demo-drive-x1'}, 400, 'lipseste_q'),
                               ({'family': 'demo-drive-x1', 'q': '   '}, 400, 'lipseste_q'),
                               ({'family': 'demo-drive-x1', 'q': 'F'}, 400, 'q_invalid'),
                               ({'family': 'demo-drive-x1', 'q': ' F '}, 400, 'q_invalid'),
                               ({'family': 'demo-drive-x1', 'q': 'F' * 41}, 400, 'q_invalid'),
                               ({'family': 'demo-drive-x1', 'q': 'F0\x0178'}, 400, 'q_invalid'),
                               ({'family': 'DEMO/..', 'q': 'F07801'}, 400, 'family_invalid'),
                               ({'family': 'nu-exista-deloc', 'q': 'F07801'}, 404, 'nu_exista')):
            with self.subTest(q=q):
                r = self.get('/api/vault/code', query_string=q)
                self.assertEqual((r.status_code, r.get_json()['code']), (status, cod))
        self.assertEqual(self.cod(q='F' * 40).status_code, 200, '40 de caractere e permis')
        self.assertEqual(self.cod(q='F0').status_code, 200, '2 caractere e permis')
        self.assertEqual(self.cod(token=None).status_code, 401)

    def test_tabelul_se_parseaza_o_data_pe_HEAD_si_cache_ul_se_reface_cand_HEAD_se_schimba(self):
        with mock.patch.object(vault, '_parseaza_tabel', wraps=vault._parseaza_tabel) as parseaza:
            self.cod()
            dupa_prima = parseaza.call_count
            self.assertEqual(dupa_prima, 2, 'fault-codes.md si parameters.md')
            self.cod(q='p0640')
            self.cod(q='F07800')
            self.assertEqual(parseaza.call_count, dupa_prima, 'acelasi HEAD: nimic reparsat')
            nou = FAULTS_X1.replace('limita prea mica', 'cauza schimbata')
            self.comite_nou('wiki/job/demo-drive-x1/fault-codes.md', nou, 'schimba tabelul')
            d = self.cod().get_json()
            self.assertEqual(parseaza.call_count, dupa_prima + 2, 'HEAD nou: se reface')
            self.assertIn('cauza schimbata', d['rows'][0]['cells'][2])

    def test_corpul_mentiunilor_reciteste_doar_ce_s_a_schimbat(self):
        self.cod()
        citite = []
        original = open

        def urmareste(cale, *a, **k):
            if isinstance(cale, str) and cale.startswith(self.vault) and cale.endswith('.md'):
                citite.append(os.path.relpath(cale, self.vault))
            return original(cale, *a, **k)
        self.comite_nou('wiki/job/demo-drive-y2/commissioning.md', '# Y2 — Commissioning\nF07801\n')
        with mock.patch('builtins.open', urmareste):
            d = self.cod(token=FULL).get_json()
        self.assertIn(('wiki/job/demo-drive-y2/commissioning.md', 2), [(m['path'], m['line']) for m in d['mentions']])
        corp = {c for c in citite if c.startswith('wiki/job/') and not c.endswith(('README.md', 'fault-codes.md', 'parameters.md'))}
        self.assertEqual(corp, {'wiki/job/demo-drive-y2/commissioning.md'}, 'doar fisierul schimbat se reciteste')

    def test_raspunsul_e_rapid_cu_cache_cald(self):
        self.cod()
        t = time.perf_counter()
        for _ in range(5):
            self.assertEqual(self.cod().status_code, 200)
        self.assertLess((time.perf_counter() - t) / 5, 0.3)


class Coduri(CuOglinda):
    """`GET /api/vault/codes`: indexul unui tabel generat, pe pagini si pe sectiuni."""

    SIEM = 'wiki/job/demo-drive-y2/fault-codes.md'

    def index(self, familie='demo-drive-y2', token=DEVICE, **extra):
        return self.get('/api/vault/codes', token=token, query_string={'family': familie, **extra})

    def cu_siemens(self):
        self.comite_nou(self.SIEM, FAULTS_S)

    def cu_multe(self, n=130):
        """parameters.md cu `n` randuri in doua sectiuni (A: n-30, B: 30), codurile p0000, p0001, ... in ordinea fisierului."""
        a = ''.join('| p%04d | Param %d | RO | Float | 0 | 0 | 9 | A | %d |\n' % (i, i, i) for i in range(n - 30))
        b = ''.join('| p%04d | Param %d | RW | Float | 1 | 0 | 9 | V | %d |\n' % (i, i, i) for i in range(n - 30, n))
        cap = '| Param | Descriere | Acces | Tip | Default | Min | Max | Unit | Pag. |\n|---|---|---|---|---|---|---|---|---|\n'
        self.comite_nou('wiki/job/demo-drive-y2/parameters.md',
                        '# P\n\n## Altul (%d)\n\n%s%s\n## Motor (30)\n\n%s%s' % (n - 30, cap, a, cap, b))

    def test_prima_pagina_forma_si_randuri_usoare(self):
        self.cu_siemens()
        r = self.index(token=FULL)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        d = r.get_json()
        self.assertEqual(set(d), {'family', 'doc', 'path', 'edition', 'stale', 'total', 'cats', 'cat', 'offset', 'limit', 'rows'})
        self.assertEqual((d['family'], d['doc'], d['path']), ('demo-drive-y2', 'fault-codes', self.SIEM))
        self.assertEqual((d['edition'], d['stale'], d['total'], d['cat'], d['offset'], d['limit']), ('DEMO S List Manual 04/2014, DOC-9 (ffff0000)', False, 7, None, 0, 50))
        self.assertEqual(d['cats'], [{'id': 'faults', 'label': 'Faults', 'count': 4}, {'id': 'alarms', 'label': 'Alarms', 'count': 2},
                                     {'id': 'safety-messages', 'label': 'Safety messages', 'count': 1}])
        self.assertEqual(len(d['rows']), 7)
        self.assertEqual(d['rows'][0], {
            'table': 'faults', 'path': self.SIEM, 'line': linie_din(FAULTS_S, '| F05050 |'), 'code': 'F05050',
            'name': 'Parallel circuit: Pulse enable', 'columns': ['Cod', 'Nume', 'Reacție', 'Confirmare', 'Pag.'],
            'cells': ['F05050', 'Parallel circuit: Pulse enable', 'Infeed: OFF2 (NONE, OFF1)<br>Vector: OFF2', 'IMMEDIATELY', '2452']})
        for rand in d['rows']:
            self.assertEqual(set(rand), {'table', 'path', 'line', 'code', 'name', 'columns', 'cells'})
            self.assertEqual(len(rand['columns']), len(rand['cells']))
            self.assertNotIn('Cauză', rand['columns'])
            self.assertNotIn('Remediu', rand['columns'])
            self.assertNotIn('Aux / detalii', rand['columns'])
        self.assertEqual(self.index().get_json(), d, 'dispozitivul si sesiunea primesc la fel (nimic exclus)')

    def test_linia_din_fisier_si_aceleasi_randuri_ca_la_cod(self):
        self.cu_siemens()
        linii = FAULTS_S.split('\n')
        for rand in self.index().get_json()['rows']:
            self.assertTrue(linii[rand['line'] - 1].startswith('| %s |' % rand['code']))
        index = self.index().get_json()['rows'][3]
        complet = self.get('/api/vault/code', query_string={'family': 'demo-drive-y2', 'q': 'F07901'}).get_json()['rows'][0]
        self.assertEqual((index['line'], index['path'], index['table'], index['code']),
                         (complet['line'], complet['path'], complet['table'], complet['code']), 'acelasi nume de campuri ca la /code')

    def test_doua_randuri_ale_aceluiasi_cod_raman_alaturate(self):
        self.cu_siemens()
        rows = self.index().get_json()['rows']
        f = [r for r in rows if r['code'] == 'F07900']
        self.assertEqual([r['name'] for r in f], ['Drive: Motor blocked/speed controller at its limit', 'Drive: Motor blocked'])
        self.assertEqual(f[1]['line'], f[0]['line'] + 1)
        self.assertEqual([r['code'] for r in rows[:4]], ['F05050', 'F07900', 'F07900', 'F07901'], 'ordinea fisierului, fara comprimare')
        self.assertEqual(self.index(cat='faults').get_json()['total'], 4, 'numarul numara randurile, nu codurile')

    def test_categoria_filtreaza_si_numara(self):
        self.cu_siemens()
        d = self.index(cat='alarms').get_json()
        self.assertEqual((d['cat'], d['total'], [r['code'] for r in d['rows']]), ('alarms', 2, ['A01000', 'A01001']))
        self.assertEqual(len(d['cats']), 3, 'lista de categorii ramane aceeasi sub filtru')
        d = self.index(cat='safety-messages').get_json()
        self.assertEqual((d['total'], [r['code'] for r in d['rows']]), (1, ['C01700']))
        plin = self.index().get_json()
        self.assertEqual(plin['total'], sum(c['count'] for c in plin['cats']))
        d = self.index(cat='faults', offset=3, limit=5).get_json()
        self.assertEqual((d['total'], [r['code'] for r in d['rows']]), (4, ['F07901']), 'offset si limit lucreaza in interiorul categoriei')

    def test_offset_si_limit(self):
        self.cu_multe(130)
        d = self.index(doc='parameters').get_json()
        self.assertEqual((d['total'], d['offset'], d['limit'], len(d['rows'])), (130, 0, 50, 50))
        self.assertEqual([r['code'] for r in d['rows']][:2], ['p0000', 'p0001'])
        d2 = self.index(doc='parameters', offset=50).get_json()
        self.assertEqual([r['code'] for r in d2['rows']], ['p%04d' % i for i in range(50, 100)], 'a doua pagina continua exact')
        d3 = self.index(doc='parameters', offset=100, limit=100).get_json()
        self.assertEqual((len(d3['rows']), d3['rows'][-1]['code'], d3['limit']), (30, 'p0129', 100))
        self.assertEqual(len(self.index(doc='parameters', limit=100).get_json()['rows']), 100)
        self.assertEqual([r['code'] for r in self.index(doc='parameters', limit=1, offset=129).get_json()['rows']], ['p0129'])
        for offset in (130, 5000):
            d = self.index(doc='parameters', offset=offset).get_json()
            self.assertEqual((d['rows'], d['total'], d['offset']), ([], 130, offset), 'dupa capat: pagina goala, nu eroare')

    def test_parametri_cu_sectiuni_si_coloane_scurte(self):
        d = self.index(familie='demo-drive-x1', doc='parameters').get_json()
        self.assertEqual((d['doc'], d['total'], d['stale']), ('parameters', 4, True))
        self.assertEqual(d['cats'], [{'id': 'grupa-a', 'label': 'Grupa A', 'count': 3}, {'id': 'grupa-b', 'label': 'Grupa B', 'count': 1}])
        self.assertEqual([r['code'] for r in d['rows']], ['01.07', '01.071', '101.07', 'p0640'])
        self.assertEqual(d['rows'][0]['columns'], ['Param', 'Descriere', 'Unit', 'Pag.'])
        self.assertEqual(d['rows'][0]['name'], 'Motor current')
        self.assertEqual(d['rows'][3]['columns'], ['Param', 'Descriere', 'Default', 'Min', 'Max', 'Unit', 'Pag.'], 'antetul sectiunii B')
        self.assertEqual(d['rows'][3]['cells'], ['p0640', 'Current limit', '1.5', '0', '9', 'A', '7'])
        self.assertEqual(d['rows'][3]['line'], linie_din(PARAMS_X1, '| p0640 |'))
        b = self.index(familie='demo-drive-x1', doc='parameters', cat='grupa-b').get_json()
        self.assertEqual((b['total'], [r['code'] for r in b['rows']]), (1, ['p0640']))

    def test_doc_implicit_e_fault_codes_si_documentul_fara_sectiuni_nu_are_categorii(self):
        d = self.index(familie='demo-drive-x1').get_json()
        self.assertEqual((d['doc'], d['path'], d['total'], d['cats']), ('fault-codes', 'wiki/job/demo-drive-x1/fault-codes.md', 5, []))
        self.assertEqual(self.index(familie='demo-drive-x1', doc='fault-codes').get_json(), d)
        self.assertEqual(self.index(familie='demo-drive-x2').get_json()['cats'], [])

    def test_o_singura_sectiune_nu_da_categorii(self):
        self.comite_nou(self.SIEM, '# F\n\n## Faults (2)\n\n| Cod | Nume | Pag. |\n|---|---|---|\n| F1 | a | 1 |\n| F2 | b | 2 |\n')
        d = self.index().get_json()
        self.assertEqual((d['cats'], d['total']), ([], 2))
        r = self.index(cat='faults')
        self.assertEqual((r.status_code, r.get_json()['code']), (400, 'cat_invalid'), 'fara categorii nu exista nicio valoare buna pentru cat')

    def test_id_urile_categoriilor_sunt_stabile_si_unice(self):
        tabel = ('# T\n\n## I/O (1)\n\n| Cod | Nume |\n|---|---|\n| a | x |\n\n## I O (1)\n\n| Cod | Nume |\n|---|---|\n| b | y |\n\n'
                 '## Warnings / Alarms (33)\n\n| Cod | Nume |\n|---|---|\n| c | z |\n\n### Sub (9)\n\n| Cod | Nume |\n|---|---|\n| d | w |\n\n'
                 '## I/O (3)\n\n| Cod | Nume |\n|---|---|\n| e | v |\n')
        self.comite_nou(self.SIEM, tabel)
        d = self.index().get_json()
        self.assertEqual(d['cats'], [{'id': 'i-o', 'label': 'I/O', 'count': 2}, {'id': 'i-o-2', 'label': 'I O', 'count': 1},
                                     {'id': 'warnings-alarms', 'label': 'Warnings / Alarms', 'count': 2}],
                         'acelasi titlu = o categorie; slug la fel = sufix; `###` nu deschide sectiune; numarul din titlu cade')
        self.assertEqual([r['code'] for r in self.index(cat='i-o').get_json()['rows']], ['a', 'e'])
        self.assertEqual([r['code'] for r in self.index(cat='warnings-alarms').get_json()['rows']], ['c', 'd'])
        self.assertEqual(self.index().get_json()['cats'], d['cats'], 'aceleasi id-uri la a doua cerere')

    def test_celulele_lungi_se_taie_si_cele_lungi_pe_nume_cad(self):
        lung = 'x' * 500
        self.comite_nou(self.SIEM, '# T\n\n| Cod | Nume | Cauză | Remediu | Reacție | Pag. |\n|---|---|---|---|---|---|\n| F1 | %s | %s | %s | %s | 3 |\n'
                        % (lung, lung, lung, lung))
        r = self.index().get_json()['rows'][0]
        self.assertEqual(r['columns'], ['Cod', 'Nume', 'Reacție', 'Pag.'])
        self.assertEqual((len(r['name']), len(r['cells'][2]), r['cells'][3]), (vault.MAX_NUME_INDEX, vault.MAX_CELULA_INDEX, '3'))
        self.assertTrue(r['name'].endswith('…') and r['cells'][2].endswith('…'))
        self.assertNotIn(lung, json.dumps(r))

    def test_familie_fara_documentul_cerut_404(self):
        for familie, doc in (('demo-drive-y2', 'fault-codes'), ('demo-drive-y2', 'parameters'), ('demo-drive-x2', 'parameters')):
            with self.subTest(familie=familie, doc=doc):
                r = self.index(familie=familie, doc=doc, token=FULL)
                self.assertEqual((r.status_code, r.get_json()['code']), (404, 'fara_tabel'))
                self.assertIn('error', r.get_json())
        self.assertEqual(self.index(familie='demo-drive-x2').status_code, 200)

    def test_tabel_exclus_pentru_dispozitiv_arata_ca_unul_lipsa(self):
        scrie(self.vault, 'references/vault-exclude.txt', LISTA + 'wiki/job/demo-drive-x1/fault-codes.md\n')
        comite(self.vault, 'regula', self.acum, 'references/vault-exclude.txt')
        reseteaza_cache()
        r = self.index(familie='demo-drive-x1')
        self.assertEqual((r.status_code, r.get_json()['code']), (404, 'fara_tabel'))
        self.assertNotIn('rows', r.get_json())
        self.assertEqual(self.index(familie='demo-drive-x1', doc='parameters').status_code, 200, 'celalalt tabel ramane')
        self.assertEqual(self.index(familie='demo-drive-x1', token=FULL).get_json()['total'], 5)
        self.assertEqual(self.login().status_code, 200)
        self.assertEqual(self.client.get('/api/vault/codes', query_string={'family': 'demo-drive-x1'}).status_code, 200, 'sesiunea vede tot')

    def test_familia_exclusa_403_dispozitivului(self):
        r = self.index(familie='demo-secret')
        self.assertEqual((r.status_code, r.get_json()['code']), (403, 'exclus'), 'inaintea lui 404, ca la /code')
        r = self.index(familie='demo-secret', token=FULL)
        self.assertEqual((r.status_code, r.get_json()['code']), (404, 'fara_tabel'), 'tokenul de masina trece de excludere; familia n-are tabele')

    def test_validari(self):
        self.cu_siemens()
        rele = [({'family': 'demo-drive-y2', 'doc': d}, 'doc_invalid') for d in ('', 'faults', 'Fault-Codes', 'fault-codes ', 'x', 'parameters.md')]
        rele += [({'family': 'demo-drive-y2', 'offset': o}, 'offset_invalid') for o in ('', '-1', 'abc', '1.5', ' 5', '+5', '1_0', '0x10', '٣', '10000001', '123456789')]
        rele += [({'family': 'demo-drive-y2', 'limit': v}, 'limit_invalid') for v in ('', '0', '101', '-5', 'abc', '5.0', ' 50', '1e2', '9' * 30)]
        rele += [({'family': 'demo-drive-y2', 'cat': c}, 'cat_invalid') for c in ('', 'Faults', 'nu-exista', 'faults ', '../x', '-faults', 'a' * 61, 'safety_messages')]
        rele += [({}, 'lipseste_family'), ({'family': 'DEMO/..'}, 'family_invalid'), ({'family': 'doar-asa'}, 'nu_exista')]
        for q, cod in rele:
            with self.subTest(q=q):
                r = self.get('/api/vault/codes', query_string=q)
                self.assertEqual((r.status_code, r.get_json()['code']), (404 if cod == 'nu_exista' else 400, cod))
                self.assertIn('error', r.get_json())
        for ok in ({'offset': '0'}, {'offset': '10000000'}, {'limit': '1'}, {'limit': '100'}, {'doc': 'parameters', 'family': 'demo-drive-x1'}):
            with self.subTest(ok=ok):
                self.assertEqual(self.index(**ok).status_code, 200)

    def test_fara_token_401_si_parametri_straini_ignorati(self):
        self.cu_siemens()
        self.assertEqual(self.index(token=None).status_code, 401)
        self.assertEqual(self.index(q='F07900', altceva='x').get_json()['total'], 7, '`q` nu filtreaza aici')

    def test_scrierea_nu_exista_pe_ruta(self):
        for metoda in ('post', 'put', 'delete', 'patch'):
            r = getattr(self.client, metoda)('/api/vault/codes?family=demo-drive-x1', headers=self.bearer(FULL))
            self.assertEqual(r.status_code, 405, metoda)

    def test_se_parseaza_o_data_pe_HEAD_ca_la_cod(self):
        with mock.patch.object(vault, '_parseaza_tabel', wraps=vault._parseaza_tabel) as parseaza:
            self.index(familie='demo-drive-x1')
            dupa_prima = parseaza.call_count
            self.assertEqual(dupa_prima, 2)
            self.index(familie='demo-drive-x1', doc='parameters', cat='grupa-b')
            self.index(familie='demo-drive-x1', offset=2)
            self.get('/api/vault/code', query_string={'family': 'demo-drive-x1', 'q': 'F07800'})
            self.assertEqual(parseaza.call_count, dupa_prima, 'acelasi HEAD: nimic reparsat, nici de /codes, nici de /code')
            self.comite_nou('wiki/job/demo-drive-x1/fault-codes.md', FAULTS_X1.replace('F07800', 'F07799'), 'schimba tabelul')
            self.assertEqual(self.index(familie='demo-drive-x1').get_json()['rows'][0]['code'], 'F07799')
            self.assertEqual(parseaza.call_count, dupa_prima + 2, 'HEAD nou: se reface')


class Recent(CuOglinda):

    URL = '/api/vault/recent'

    def setUp(self):
        super().setUp()
        from database import get_db
        conn = get_db()                                     # baza e a clasei, nu a testului: lista tinuta de un test nu trece in altul
        conn.execute('DELETE FROM app_settings WHERE key = ?', (vault.CHEIE_RECENT,))
        conn.commit()
        conn.close()

    def intrare(self, cale='wiki/job/demo-drive-x1/commissioning.md', la='2026-12-07T10:00:00.000Z', **x):
        return {'path': cale, 'title': x.pop('title', 'Titlu'), 'page': x.pop('page', None), 'pages': x.pop('pages', None), 'at': la, **x}

    def test_gol_la_inceput_si_forma(self):
        r = self.get(self.URL)
        self.assertEqual((r.status_code, r.get_json()), (200, {'items': []}))

    def test_put_si_get_cu_tokenul_de_dispozitiv(self):
        r = self.put(self.URL, {'items': [self.intrare(page=3, pages=40)]})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json(), {'items': [{'path': 'wiki/job/demo-drive-x1/commissioning.md', 'title': 'Titlu', 'page': 3, 'pages': 40,
                                                   'at': '2026-12-07T10:00:00.000Z'}]})
        self.assertEqual(self.get(self.URL).get_json(), r.get_json())
        self.assertEqual(self.get(self.URL, token=FULL).get_json(), r.get_json())

    def test_unirea_pe_cale_cu_at_mai_nou_si_ordinea(self):
        self.put(self.URL, {'items': [self.intrare('a.md', '2026-12-01T00:00:00Z', title='A1'), self.intrare('b.md', '2026-12-02T00:00:00Z')]})
        r = self.put(self.URL, {'items': [self.intrare('a.md', '2026-12-03T00:00:00Z', title='A2', page=5), self.intrare('c.md', '2026-11-30T00:00:00Z')]})
        self.assertEqual([(e['path'], e['title'], e['page']) for e in r.get_json()['items']],
                         [('a.md', 'A2', 5), ('b.md', 'Titlu', None), ('c.md', 'Titlu', None)])
        vechi = self.put(self.URL, {'items': [self.intrare('a.md', '2026-11-01T00:00:00Z', title='VECHI')]})
        self.assertEqual(vechi.get_json()['items'][0]['title'], 'A2', 'o intrare mai veche nu o strica pe cea tinuta')

    def test_aceeasi_cerere_de_doua_ori_da_aceeasi_stare(self):
        corp = {'items': [self.intrare('a.md', '2026-12-01T00:00:00Z'), self.intrare('b.md', '2026-12-02T00:00:00Z')]}
        unu = self.put(self.URL, corp).get_json()
        doi = self.put(self.URL, corp).get_json()
        self.assertEqual(unu, doi)
        self.assertEqual(len(doi['items']), 2)

    def test_taiat_la_20(self):
        items = [self.intrare('n%02d.md' % i, '2026-11-%02dT00:00:00Z' % (i + 1)) for i in range(25)]
        r = self.put(self.URL, {'items': items[:15]})
        r = self.put(self.URL, {'items': items[15:]})
        cai = [e['path'] for e in r.get_json()['items']]
        self.assertEqual(len(cai), 20)
        self.assertEqual(cai[0], 'n24.md')
        self.assertEqual(cai[-1], 'n05.md')

    def test_aceeasi_cale_de_doua_ori_in_aceeasi_cerere(self):
        r = self.put(self.URL, {'items': [self.intrare('a.md', '2026-12-03T00:00:00Z', title='nou'), self.intrare('a.md', '2026-12-01T00:00:00Z', title='vechi')]})
        self.assertEqual([(e['path'], e['title']) for e in r.get_json()['items']], [('a.md', 'nou')])

    def test_calea_se_normalizeaza_ca_in_restul_fisierului(self):
        r = self.put(self.URL, {'items': [self.intrare('wiki\\\\job//a.md')]})
        self.assertEqual(r.get_json()['items'][0]['path'], 'wiki/job/a.md')

    def test_data_cu_fus_orar_se_aduce_la_UTC(self):
        r = self.put(self.URL, {'items': [self.intrare('a.md', '2026-12-07T12:00:00+02:00')]})
        self.assertEqual(r.get_json()['items'][0]['at'], '2026-12-07T10:00:00.000Z')

    def test_intrari_invalide_dau_400_si_nu_scriu_nimic(self):
        valid = self.intrare('ok.md')
        rele = {
            'cale cu ..': self.intrare('wiki/../x.md'), 'cale absoluta': self.intrare('/etc/passwd'), 'cale cu litera de unitate': self.intrare('C:/x.md'),
            'componenta ascunsa': self.intrare('wiki/.git/config'), 'cale goala': self.intrare(''), 'cale lipsa': {'title': 't', 'at': '2026-12-07T10:00:00Z'},
            'cale numar': self.intrare(5), 'cale cu caracter de control': self.intrare('a\x00b.md'),
            'titlu prea lung': self.intrare(title='x' * 201), 'titlu numar': self.intrare(title=5), 'titlu lipsa': {'path': 'a.md', 'at': '2026-12-07T10:00:00Z'},
            'page zero': self.intrare(page=0), 'page text': self.intrare(page='3'), 'page bool': self.intrare(page=True), 'page float': self.intrare(page=1.5),
            'pages negativ': self.intrare(pages=-1), 'pages enorm': self.intrare(pages=10 ** 9),
            'at prost': self.intrare(la='ieri'), 'at lipsa': {'path': 'a.md', 'title': 't'}, 'at numar': self.intrare(la=1796000000),
            'at in viitor': self.intrare(la='2999-01-01T00:00:00Z'), 'at an 0001': self.intrare(la='0001-01-01T00:00:00+14:00'),
            'nu e obiect': 'a.md',
        }
        for nume, rea in rele.items():
            with self.subTest(nume):
                r = self.put(self.URL, {'items': [valid, rea]})
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertEqual(r.get_json()['code'], 'item_invalid')
                self.assertIn('items[1]', r.get_json()['error'])
        self.assertEqual(self.get(self.URL).get_json(), {'items': []}, 'un lot cu o intrare rea nu scrie nici intrarea buna')

    def test_corp_invalid(self):
        for nume, corp in (('fara items', {}), ('items nu e lista', {'items': 'a'}), ('items obiect', {'items': {}}), ('lista goala sus', [])):
            with self.subTest(nume):
                r = self.put(self.URL, corp)
                self.assertEqual((r.status_code, r.get_json()['code']), (400, 'corp_invalid'))
        r = self.client.put(self.URL, data='nu e json', content_type='text/plain', headers=self.bearer(DEVICE))
        self.assertEqual((r.status_code, r.get_json()['code']), (400, 'corp_invalid'))
        r = self.put(self.URL, {'items': [self.intrare('a.md')] * 101})
        self.assertEqual((r.status_code, r.get_json()['code']), (400, 'prea_multe'))
        r = self.client.put(self.URL, data=b'{"items": []}' + b' ' * (vault.MAX_CORP_RECENT + 1), content_type='application/json',
                            headers=self.bearer(DEVICE))
        self.assertEqual((r.status_code, r.get_json()['code']), (413, 'corp_prea_mare'))
        self.assertEqual(self.put(self.URL, {'items': []}).status_code, 200, 'lista goala: fara efect, nu eroare')

    def test_campurile_necunoscute_se_ignora(self):
        r = self.put(self.URL, {'items': [self.intrare(extra='x')], 'altceva': 1})
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('extra', r.get_json()['items'][0])

    def test_fara_token_401(self):
        self.assertEqual(self.get(self.URL, token=None).status_code, 401)
        r = self.put(self.URL, {'items': [self.intrare()]}, token=None)
        self.assertEqual(r.status_code, 401)
        self.assertEqual(self.get(self.URL).get_json(), {'items': []})

    def test_un_token_gresit_401(self):
        self.assertEqual(self.get(self.URL, token='gresit').status_code, 401)
        self.assertEqual(self.put(self.URL, {'items': [self.intrare()]}, token='gresit').status_code, 401)

    def test_sesiunea_cu_pin_cere_csrf_la_PUT(self):
        self.assertEqual(self.login().status_code, 200)
        r = self.client.put(self.URL, json={'items': [self.intrare()]})
        self.assertEqual(r.status_code, 403, 'PUT-ul cu cookie de sesiune fara antetul CSRF nu trece')
        self.assertEqual(self.client.get(self.URL).get_json(), {'items': []})

    def test_dispozitivul_poate_scrie_doar_aici_sub_api_vault(self):
        from utils import device_token_denied
        self.assertFalse(device_token_denied('PUT', self.URL))
        self.assertFalse(device_token_denied('GET', self.URL))
        for metoda in ('POST', 'DELETE', 'PATCH'):
            self.assertTrue(device_token_denied(metoda, self.URL), metoda)
        for cale in ('/api/vault/tree', '/api/vault/home', '/api/vault/family', '/api/vault/code', '/api/vault/note', '/api/vault/recentx',
                     '/api/vault/recent/', '/vault-file/a.md'):
            self.assertTrue(device_token_denied('PUT', cale), cale)

    def test_dispozitivul_nu_vede_intrarile_excluse_dar_ele_raman_pentru_ceilalti(self):
        corp = {'items': [self.intrare('wiki/job/demo-secret/commissioning.md', '2026-12-02T00:00:00Z'),
                          self.intrare('raw/demo-secret/s.pdf', '2026-12-03T00:00:00Z'),
                          self.intrare('wiki/job/demo-drive-x1/commissioning.md', '2026-12-01T00:00:00Z')]}
        r = self.put(self.URL, corp, token=FULL)
        self.assertEqual(len(r.get_json()['items']), 3)
        self.assertEqual([e['path'] for e in self.get(self.URL).get_json()['items']], ['wiki/job/demo-drive-x1/commissioning.md'])
        r = self.put(self.URL, {'items': [self.intrare('x.md', '2026-12-04T00:00:00Z')]})          # un PUT al dispozitivului nu le pierde
        self.assertEqual([e['path'] for e in r.get_json()['items']], ['x.md', 'wiki/job/demo-drive-x1/commissioning.md'])
        self.assertEqual(len(self.get(self.URL, token=FULL).get_json()['items']), 4)

    def test_dispozitivul_fara_vault_nu_primeste_nimic(self):
        self.put(self.URL, {'items': [self.intrare('a.md')]}, token=FULL)
        from utils import set_app_setting
        set_app_setting('obsidian_vault_path', '')
        self.assertEqual(self.get(self.URL).get_json(), {'items': []})
        self.assertEqual(len(self.get(self.URL, token=FULL).get_json()['items']), 1)

    def test_valoare_stricata_in_baza_nu_strica_cererea(self):
        from utils import set_app_setting
        set_app_setting(vault.CHEIE_RECENT, 'nu e json')
        with self.assertLogs('pif_dashboard', 'WARNING'):
            self.assertEqual(self.get(self.URL).get_json(), {'items': []})
        r = self.put(self.URL, {'items': [self.intrare('a.md')]})
        self.assertEqual(len(r.get_json()['items']), 1)
        set_app_setting(vault.CHEIE_RECENT, json.dumps([{'path': '../x', 'at': 'x'}, {'path': 'ok.md', 'title': 't', 'page': None, 'pages': None,
                                                          'at': '2026-12-07T10:00:00.000Z'}, 5]))
        self.assertEqual([e['path'] for e in self.get(self.URL).get_json()['items']], ['ok.md'], 'ce nu trece validarea se ignora')

    def test_cheia_nu_strica_backup_ul(self):
        self.put(self.URL, {'items': [self.intrare('a.md')]})
        r = self.client.get('/api/backup', headers=self.bearer(FULL))
        self.assertEqual(r.status_code, 200)
        setari = {s['key']: s['value'] for s in r.get_json()['app_settings']}
        self.assertEqual(json.loads(setari[vault.CHEIE_RECENT])[0]['path'], 'a.md')
        self.assertEqual(self.client.get('/api/backup', headers=self.bearer(DEVICE)).status_code, 401, 'dispozitivul tot nu are backup')

    def test_baza_ocupata_da_503_si_nu_scrie(self):
        import sqlite3
        import database
        real = database.get_db

        class Ocupata:
            def __init__(self, conn):
                self.conn = conn

            def execute(self, sql, *a):
                if sql.startswith('BEGIN'):
                    raise sqlite3.OperationalError('database is locked')
                return self.conn.execute(sql, *a)

            def __getattr__(self, nume):
                return getattr(self.conn, nume)

        with mock.patch.object(vault, 'get_db', lambda: Ocupata(real())):
            r = self.put(self.URL, {'items': [self.intrare('a.md')]})
        self.assertEqual((r.status_code, r.get_json()['code']), (503, 'ocupat'))
        self.assertEqual(self.get(self.URL).get_json(), {'items': []})


if __name__ == '__main__':
    unittest.main()
