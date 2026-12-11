"""Salvarea unei note din Torqa: `PUT /api/vault/note` (`blueprints/vault.py`), `rev` si `editable` pe `GET /api/vault/note`, lacatul oglinzii
(`obsidian.blocare_vault`) si marcajul „generat” (`obsidian.nota_generata`).

Pazite aici, toate tacute daca se strica:
  - o salvare reusita ajunge in „remote”: comit ca „PIF Dashboard”, mesajul `torqa: edit <cale>`, doar fisierul ei, oglinda ramane superficiala si curata;
  - `base` vechi da 409 cu continutul si `rev`-ul de acum, nimic scris; acelasi continut de doua ori da 200 fara al doilea comit; doua salvari simultane pe
    acelasi fisier: una 200, una 409;
  - un push respins se reia o singura data de la capat (cu `base` verificat din nou); al doilea esec, orice alta eroare git, un timeout sau lacatul ocupat dau
    503 si lasa oglinda curata (`git status` gol, HEAD = origin/main); nicio credentiala nu ajunge in raspuns sau in log;
  - doar `.md` existente, urmarite de git, sub wiki/, notes/, inbox/; nu `references/`, `tools/`, `.claude/`, radacina, alte tipuri, legaturi simbolice;
    nu `fault-codes.md`, `parameters.md` si notele care se declara generate; notele noi nu se creeaza (404);
  - corpul: chei necunoscute, tipuri, `base`, NUL, surogate, peste 1 MiB, CRLF -> LF, newline final;
  - tokenul de dispozitiv NU salveaza (401, fara exceptie in `utils`); `editable` e false pentru el;
  - `sync_project_frontmatter` si reimprospatarea oglinzii tin acelasi lacat.
Git e real: un depozit „remote” gol (bare) si o oglinda superficiala (`--depth 1`) intr-un director temporar; nimic nu atinge reteaua sau oglinda reala.
Date inventate (`Client Exemplu`, `wiki/job/familie-exemplu/...`).
"""

import hashlib
import os
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

from _aplicatia import CuAplicatia, DEVICE, FULL
from blueprints import obsidian, vault
from test_vault_cititor import reseteaza_lista

FAM = 'wiki/job/familie-exemplu/'
NOTA = FAM + 'note.md'
GIT = ['git', '-c', 'user.name=Seed', '-c', 'user.email=seed@example.invalid', '-c', 'commit.gpgsign=false']
ORIGINAL_GIT = obsidian._git

FISIERE = {
    NOTA: b'# Nota\nprima linie\n',
    FAM + 'field-notes.md': ('# Field notes\n\n> Lectii din lucrari.\n'
                             '> Referinta e in [parameters.md](parameters.md) (generat din DB, nu se editeaza manual).\n').encode(),
    FAM + 'fault-codes.md': ('# Fault & Warning Codes\n\n> **Topic:** familie-exemplu\n'
                             '> **Generated:** 2026-09-25  ·  AUTO-GENERATED — do not edit by hand; regenerate with `export.py`\n').encode(),
    FAM + 'parameters.md': b'# Parameters\n\nfara niciun marcaj\n',
    FAM + 'compilat.md': b'---\ngenerated: {by: process:claims-compile, at: 2026-10-09}\n---\n# Tabel compilat\n',
    FAM + 'scris-de-claude.md': b'---\ngenerated: {by: claude/opus-5.5, at: 2026-10-09}\n---\n# Nota scrisa de model\n',
    FAM + 'crlf.md': b'# CRLF\r\nlinia doi\r\n',
    FAM + 'latin1.md': b'# Nota\n\xe9 ca in Latin-1\n',
    FAM + '[x] *.md': b'# Nume cu caractere de glob\n',
    FAM + 'imagine.png': b'\x89PNG\r\n\x1a\n',
    'wiki/job/meta/registru.md': ('# Registru\n\n> **Fișier GENERAT** din `ledger.jsonl` de `evolve.py view`; nu-l edita\n'
                                  '> de mână.\n').encode(),
    'wiki/job/meta/harta.md': b'# Harta\n\n> Generat de tools/gen-harti-index.py din raw/.idx; nu se editeaz\xc4\x83 de m\xc3\xa2n\xc4\x83.\n',
    'wiki/job/projects/client-exemplu/proiect-exemplu/README.md': b'---\nstatus: pregatire\nnume: Proiect Exemplu\n---\n# Proiect Exemplu\n',
    'notes/atomic/idee.md': b'# Idee\n',
    'inbox/captura.md': b'# Captura\n',
    'references/privat.md': b'# Privat\n',
    'references/vault-exclude.txt': b'wiki/personal/\n',
    'wiki/personal/jurnal.md': b'# Jurnal\n',
    'tools/x.md': b'# Tool\n',
    '.claude/regula.md': b'# Regula\n',
    'README.md': b'# Radacina\n',
}


def g(cwd, *args):
    r = subprocess.run([*GIT, *args], cwd=cwd, capture_output=True, text=True)
    assert r.returncode == 0, (args, r.stderr)
    return r.stdout.strip()


def sha(octeti):
    return hashlib.sha256(octeti).hexdigest()


class CuOglindaGit(CuAplicatia):
    """Oglinda (clona superficiala), remote-ul (bare) si o a doua clona, `alt`, din care „alt scriitor” impinge in remote."""

    def setUp(self):
        super().setUp()
        self.patch(self.app_module, 'RATE_LIMIT', 100000)
        radacina = self.dir_temp()
        self.bare = os.path.join(radacina, 'remote.git')
        seed = os.path.join(radacina, 'seed')
        self.vault = os.path.join(radacina, 'oglinda')
        self.alt = os.path.join(radacina, 'alt')
        g(radacina, 'init', '-q', '--bare', '-b', 'main', self.bare)
        os.makedirs(seed)
        g(seed, 'init', '-q', '-b', 'main')
        for rel, c in FISIERE.items():
            cale = os.path.join(seed, *rel.split('/'))
            os.makedirs(os.path.dirname(cale), exist_ok=True)
            with open(cale, 'wb') as fh:
                fh.write(c)
        os.symlink(os.path.join('..', '..', '..', 'tools', 'x.md'), os.path.join(seed, 'wiki', 'job', 'familie-exemplu', 'legatura.md'))
        g(seed, 'add', '.')
        g(seed, 'commit', '-q', '-m', 'seed')
        g(seed, 'remote', 'add', 'origin', self.bare)
        g(seed, 'push', '-q', 'origin', 'main')
        url = 'file://' + self.bare
        g(radacina, 'clone', '-q', '--depth', '1', '--branch', 'main', url, self.vault)         # ca pe server: superficiala
        g(radacina, 'clone', '-q', '--branch', 'main', url, self.alt)
        from utils import set_app_setting
        set_app_setting('obsidian_vault_path', self.vault)
        reseteaza_lista()
        self.addCleanup(reseteaza_lista)
        self.patch(vault, '_maybe_refresh_vault', mock.Mock())
        self.comenzi = []

    # ---- ajutoare

    def citeste_disc(self, rel):
        with open(os.path.join(self.vault, *rel.split('/')), 'rb') as fh:
            return fh.read()

    def alt_scrie(self, rel, continut):
        """Alt scriitor: modifica `rel` in `alt` si impinge in remote (oglinda nu stie)."""
        cale = os.path.join(self.alt, *rel.split('/'))
        with open(cale, 'wb') as fh:
            fh.write(continut)
        g(self.alt, 'add', '--', rel)
        g(self.alt, 'commit', '-q', '-m', 'alt: ' + rel)
        g(self.alt, 'push', '-q', 'origin', 'main')

    def remote(self, *args):
        return g(self.bare, *args)

    def remote_continut(self, rel):
        r = subprocess.run(['git', 'show', 'main:' + rel], cwd=self.bare, capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def comituri_remote(self):
        return int(self.remote('rev-list', '--count', 'main'))

    def asteapta_curat(self):
        """Oglinda curata: niciun fisier modificat sau pregatit, HEAD = origin/main."""
        self.assertEqual(g(self.vault, 'status', '--porcelain', '--untracked-files=no'), '')
        self.assertEqual(g(self.vault, 'rev-parse', 'HEAD'), g(self.vault, 'rev-parse', 'origin/main'))

    def get(self, rel, token=FULL):
        r = self.client.get('/api/vault/note', query_string={'path': rel}, headers=self.bearer(token) if token else {})
        return r

    def put(self, rel, continut, base, token=FULL, **extra):
        corp = {'path': rel, 'content': continut, 'base': base}
        corp.update(extra)
        return self.client.put('/api/vault/note', json=corp, headers=self.bearer(token) if token else {})

    def rev(self, rel):
        return sha(self.citeste_disc(rel))

    def urmareste_git(self, cand_push=None):
        """Inlocuieste `obsidian._git` cu un invelis care noteaza comenzile; `cand_push(n)` ruleaza inainte de al n-lea push (n de la 1)."""
        impinse = []

        def invelis(args, cwd=None, timeout=90):
            self.comenzi.append((list(args), timeout))
            if 'push' in args:
                impinse.append(1)
                if cand_push is not None:
                    cand_push(len(impinse))
            return ORIGINAL_GIT(args, cwd=cwd, timeout=timeout)

        self.patch(obsidian, '_git', invelis)
        return impinse


class GetRevEditable(CuOglindaGit):

    def test_rev_e_sha256_al_octetilor_si_editable_pe_note_obisnuite(self):
        r = self.get(NOTA)
        self.assertEqual(r.status_code, 200)
        j = r.get_json()
        self.assertEqual((j['rev'], j['editable']), (sha(FISIERE[NOTA]), True))
        self.assertEqual(j['content'], '# Nota\nprima linie\n')

    def test_rev_se_calculeaza_pe_octeti_nu_pe_content(self):
        j = self.get(FAM + 'crlf.md').get_json()
        self.assertEqual(j['content'], '# CRLF\nlinia doi\n')
        self.assertEqual(j['rev'], sha(FISIERE[FAM + 'crlf.md']))
        self.assertNotEqual(j['rev'], sha(j['content'].encode()))

    def test_editable_pe_fiecare_fel_de_cale(self):
        da = (NOTA, FAM + 'field-notes.md', FAM + 'scris-de-claude.md', FAM + 'crlf.md', 'notes/atomic/idee.md', 'inbox/captura.md',
              FAM + '[x] *.md', 'wiki/personal/jurnal.md')
        nu = ('references/privat.md', 'tools/x.md', '.claude/regula.md', 'README.md',
              FAM + 'fault-codes.md', FAM + 'parameters.md', FAM + 'compilat.md', 'wiki/job/meta/registru.md', 'wiki/job/meta/harta.md',
              FAM + 'latin1.md', FAM + 'legatura.md')
        for rel in da:
            with self.subTest(rel=rel, asteptat=True):
                self.assertIs(self.get(rel).get_json()['editable'], True)
        for rel in nu:
            with self.subTest(rel=rel, asteptat=False):
                r = self.get(rel)
                self.assertEqual(r.status_code, 200)
                self.assertIs(r.get_json()['editable'], False)

    def test_dispozitivul_citeste_dar_nu_poate_salva(self):
        j = self.get(NOTA, token=DEVICE).get_json()
        self.assertEqual((j['rev'], j['editable']), (sha(FISIERE[NOTA]), False))
        self.assertEqual(self.get('wiki/personal/jurnal.md', token=DEVICE).status_code, 403, 'excluderile de la citire raman')

    def test_sesiunea_vede_editable(self):
        self.assertEqual(self.login().status_code, 200)
        self.assertIs(self.client.get('/api/vault/note', query_string={'path': NOTA}).get_json()['editable'], True)


class MarcajulGenerat(unittest.TestCase):
    """`obsidian.nota_generata`: ce marcaj spune „nu edita”, fara sa prinda notele scrise de mana care doar trimit la un tabel generat."""

    def test_marcajele_din_vault(self):
        generate = {
            'banner de tabel': FISIERE[FAM + 'fault-codes.md'],
            'fisier GENERAT': FISIERE['wiki/job/meta/registru.md'],
            'generat de tools': FISIERE['wiki/job/meta/harta.md'],
            'frontmatter process:': FISIERE[FAM + 'compilat.md'],
            'index de proiecte': '# Proiecte — registru\n\n> **Generat de `tools/gen-projects-index.py`. Nu edita manual.**\n'.encode(),
            'cu frontmatter si banner': b'---\ntype: Index\n---\n# T\n\n> Generat de tools/x.py; nu se edit\xc4\x83 de m\xc3\xa2n\xc4\x83.\n',
            'CRLF': b'# T\r\n\r\n> Generated: 2026-01-01 \xc2\xb7 AUTO-GENERATED \xe2\x80\x94 do not edit by hand\r\n',
        }
        for nume, octeti in generate.items():
            with self.subTest(nume):
                self.assertTrue(obsidian.nota_generata(octeti))

    def test_ce_nu_e_generat(self):
        scrise = {
            'trimite la un tabel generat': FISIERE[FAM + 'field-notes.md'],
            'generated: claude/': FISIERE[FAM + 'scris-de-claude.md'],
            'note obisnuite': FISIERE[NOTA],
            'nu edita in corp, nu in banner': b'# T\n\nExplic: nu edita parametrul 1234 direct.\n',
            'banner care nu incepe cu Generat': b'# T\n\n> Atentie: nu edita manual fisierul X.\n',
            'dupa primele 40 de randuri': b'# T\n' + b'x\n' * 60 + b'> Generat de tools/x.py; nu edita.\n',
            'goala': b'',
        }
        for nume, octeti in scrise.items():
            with self.subTest(nume):
                self.assertFalse(obsidian.nota_generata(octeti))


class SalvareReusita(CuOglindaGit):

    def test_comitul_ajunge_in_remote_cu_autorul_si_mesajul_cerute(self):
        inainte = self.comituri_remote()
        base = self.rev(NOTA)
        r = self.put(NOTA, '# Nota\nprima linie\nlinie noua\n', base)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        j = r.get_json()
        nou = b'# Nota\nprima linie\nlinie noua\n'
        self.assertEqual(set(j), {'path', 'rev', 'mtime', 'commit'})
        self.assertEqual((j['path'], j['rev']), (NOTA, sha(nou)))
        self.assertGreater(j['mtime'], 0)
        self.assertEqual(self.comituri_remote(), inainte + 1)
        self.assertEqual(j['commit'], self.remote('rev-parse', 'main'))
        self.assertEqual(self.remote('log', '-1', '--format=%an|%s', 'main'), 'PIF Dashboard|torqa: edit ' + NOTA)
        self.assertEqual(self.remote('show', '--name-only', '--format=', 'main'), NOTA)
        self.assertEqual(self.remote_continut(NOTA), nou)
        self.assertEqual(self.citeste_disc(NOTA), nou)
        self.asteapta_curat()
        self.assertEqual(g(self.vault, 'rev-parse', '--is-shallow-repository'), 'true', 'oglinda ramane superficiala')

    def test_dupa_salvare_get_da_rev_nou_si_o_a_doua_salvare_cu_el_merge(self):
        r1 = self.put(NOTA, 'unu\n', self.rev(NOTA)).get_json()
        self.assertEqual(self.get(NOTA).get_json()['rev'], r1['rev'])
        r2 = self.put(NOTA, 'doi\n', r1['rev'])
        self.assertEqual(r2.status_code, 200, r2.get_data(as_text=True))
        self.assertEqual(self.remote_continut(NOTA), b'doi\n')

    def test_sesiunea_cu_csrf_salveaza(self):
        self.assertEqual(self.login().status_code, 200)
        self.client.get('/api/vault/note', query_string={'path': NOTA})
        csrf = {'X-CSRF-Token': self.client.get_cookie('csrf_token').value}
        r = self.client.put('/api/vault/note', json={'path': NOTA, 'content': 'din browser\n', 'base': self.rev(NOTA)}, headers=csrf)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(self.remote_continut(NOTA), b'din browser\n')
        r = self.client.put('/api/vault/note', json={'path': NOTA, 'content': 'x\n', 'base': self.rev(NOTA)})
        self.assertEqual(r.status_code, 403, 'sesiunea fara CSRF')

    def test_sfarsituri_de_linie_si_newline_final(self):
        cazuri = (('a\r\nb\r\n', b'a\nb\n'), ('a\rb', b'a\nb\n'), ('fara newline', b'fara newline\n'), ('', b'\n'),
                  ('mixt\r\nunu\rdoi\ntrei', b'mixt\nunu\ndoi\ntrei\n'), ('ț și ă \U0001F600\n', 'ț și ă \U0001F600\n'.encode()))
        for continut, asteptat in cazuri:
            with self.subTest(continut=continut):
                r = self.put(NOTA, continut, self.rev(NOTA))
                self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
                self.assertEqual(self.remote_continut(NOTA), asteptat)
                self.assertEqual(r.get_json()['rev'], sha(asteptat))

    def test_un_nume_cu_caractere_de_glob_schimba_doar_acel_fisier(self):
        rel = FAM + '[x] *.md'
        r = self.put(rel, 'nou\n', self.rev(rel))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(self.remote('show', '--name-only', '--format=', 'main'), rel)

    def test_cerere_repetata_da_200_fara_al_doilea_comit(self):
        base = self.rev(NOTA)
        r1 = self.put(NOTA, 'schimbat\n', base)
        n = self.comituri_remote()
        r2 = self.put(NOTA, 'schimbat\n', base)                  # raspunsul primului s-a pierdut, clientul retrimite cu acelasi `base`
        self.assertEqual((r1.status_code, r2.status_code), (200, 200), r2.get_data(as_text=True))
        self.assertEqual(self.comituri_remote(), n, 'niciun comit nou')
        self.assertEqual((r2.get_json()['rev'], r2.get_json()['commit']), (r1.get_json()['rev'], r1.get_json()['commit']))

    def test_continut_identic_cu_cel_de_pe_disc_nu_comite(self):
        n = self.comituri_remote()
        r = self.put(NOTA, FISIERE[NOTA].decode(), self.rev(NOTA))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.comituri_remote(), n)
        self.assertEqual(r.get_json()['commit'], g(self.vault, 'rev-parse', 'HEAD'))
        self.asteapta_curat()

    def test_oglinda_in_urma_se_aduce_la_zi_inainte_de_scriere(self):
        self.alt_scrie(FAM + 'field-notes.md', b'# alt scriitor\n')             # alt fisier: nu e conflict
        r = self.put(NOTA, 'a mea\n', self.rev(NOTA))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(self.remote_continut(FAM + 'field-notes.md'), b'# alt scriitor\n')
        self.assertEqual(self.remote_continut(NOTA), b'a mea\n')
        self.asteapta_curat()
        self.assertEqual(g(self.vault, 'rev-parse', '--is-shallow-repository'), 'true')


class Conflicte(CuOglindaGit):

    def test_base_vechi_da_409_cu_continutul_si_rev_de_acum(self):
        vechi = self.rev(NOTA)
        self.alt_scrie(NOTA, b'# Nota\nscrisa din alta parte\n')
        n = self.comituri_remote()
        r = self.put(NOTA, 'editarea mea\n', vechi)
        self.assertEqual(r.status_code, 409, r.get_data(as_text=True))
        j = r.get_json()
        self.assertEqual((j['error'], j['code'], j['content'], j['rev']),
                         ('conflict', 'conflict', '# Nota\nscrisa din alta parte\n', sha(b'# Nota\nscrisa din alta parte\n')))
        self.assertEqual(self.comituri_remote(), n)
        self.assertEqual(self.remote_continut(NOTA), b'# Nota\nscrisa din alta parte\n')
        self.asteapta_curat()
        # clientul isi refoloseste `rev`-ul primit
        self.assertEqual(self.put(NOTA, 'editarea mea\n', j['rev']).status_code, 200)

    def test_conflictul_da_continutul_cu_sfarsituri_de_linie_ca_in_get(self):
        self.alt_scrie(FAM + 'crlf.md', b'# alt\r\nlinie\r\n')
        j = self.put(FAM + 'crlf.md', 'x\n', self.rev(FAM + 'crlf.md')).get_json()
        self.assertEqual(j['content'], '# alt\nlinie\n')
        self.assertEqual(j['rev'], sha(b'# alt\r\nlinie\r\n'))

    def test_doua_salvari_pe_acelasi_fisier_una_castiga_a_doua_primeste_409(self):
        base = self.rev(NOTA)
        r1 = self.put(NOTA, 'prima\n', base)
        r2 = self.put(NOTA, 'a doua\n', base)
        self.assertEqual((r1.status_code, r2.status_code), (200, 409))
        self.assertEqual(r2.get_json()['content'], 'prima\n')
        self.assertEqual(self.remote_continut(NOTA), b'prima\n')

    def test_doua_salvari_simultane_pe_acelasi_fisier(self):
        base = self.rev(NOTA)
        bariera = threading.Barrier(2)
        rezultate = {}

        def salveaza(nume, continut):
            client = self.app_module.app.test_client()
            bariera.wait(5)
            r = client.put('/api/vault/note', json={'path': NOTA, 'content': continut, 'base': base}, headers=self.bearer(FULL))
            rezultate[nume] = (r.status_code, r.get_json())

        fire = [threading.Thread(target=salveaza, args=(n, c)) for n, c in (('a', 'varianta a\n'), ('b', 'varianta b\n'))]
        for f in fire:
            f.start()
        for f in fire:
            f.join(30)
        self.assertEqual(sorted(s for s, _ in rezultate.values()), [200, 409], rezultate)
        castigator = next(n for n, (s, _) in rezultate.items() if s == 200)
        pierdut = next(n for n, (s, _) in rezultate.items() if s == 409)
        self.assertEqual(rezultate[pierdut][1]['content'], 'varianta %s\n' % castigator)
        self.assertEqual(self.remote_continut(NOTA), ('varianta %s\n' % castigator).encode())
        self.asteapta_curat()

    def test_salvari_simultane_pe_fisiere_diferite_raman_amandoua(self):
        bariera = threading.Barrier(2)
        rezultate = []

        def salveaza(rel, continut):
            client = self.app_module.app.test_client()
            bariera.wait(5)
            r = client.put('/api/vault/note', json={'path': rel, 'content': continut, 'base': self.rev(rel)}, headers=self.bearer(FULL))
            rezultate.append(r.status_code)

        fire = [threading.Thread(target=salveaza, args=a) for a in ((NOTA, 'unu\n'), ('inbox/captura.md', 'doi\n'))]
        for f in fire:
            f.start()
        for f in fire:
            f.join(30)
        self.assertEqual(rezultate, [200, 200])
        self.assertEqual((self.remote_continut(NOTA), self.remote_continut('inbox/captura.md')), (b'unu\n', b'doi\n'))


class PushRespins(CuOglindaGit):

    def test_respins_o_data_apoi_reuseste(self):
        n = self.comituri_remote()

        def concurent(nr):
            if nr == 1:
                self.alt_scrie(FAM + 'field-notes.md', b'# impins intre fetch si push\n')

        impinse = self.urmareste_git(concurent)
        r = self.put(NOTA, 'dupa reincercare\n', self.rev(NOTA))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(len(impinse), 2, 'un push respins si unul reusit')
        self.assertEqual(self.comituri_remote(), n + 2, 'comitul concurent si al nostru')
        self.assertEqual(self.remote_continut(NOTA), b'dupa reincercare\n')
        self.assertEqual(self.remote_continut(FAM + 'field-notes.md'), b'# impins intre fetch si push\n')
        self.assertEqual(r.get_json()['commit'], self.remote('rev-parse', 'main'))
        self.asteapta_curat()
        resets = [a for a, _ in self.comenzi if a[:2] == ['reset', '--hard']]
        self.assertGreaterEqual(len(resets), 3, 'reset dupa respingere, apoi cate unul la fiecare incercare')

    def test_la_reincercare_base_se_verifica_din_nou(self):
        def concurent(nr):
            if nr == 1:
                self.alt_scrie(NOTA, b'# Nota\nalt scriitor, aceeasi nota\n')

        impinse = self.urmareste_git(concurent)
        n = self.comituri_remote()
        r = self.put(NOTA, 'a mea\n', self.rev(NOTA))
        self.assertEqual(r.status_code, 409, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['content'], '# Nota\nalt scriitor, aceeasi nota\n')
        self.assertEqual(len(impinse), 1)
        self.assertEqual(self.comituri_remote(), n + 1)
        self.asteapta_curat()

    def test_respins_de_doua_ori_da_503_si_oglinda_ramane_curata(self):
        n = self.comituri_remote()

        def concurent(nr):
            self.alt_scrie(FAM + 'field-notes.md', ('# impins %d\n' % nr).encode())

        impinse = self.urmareste_git(concurent)
        r = self.put(NOTA, 'nu ajunge\n', self.rev(NOTA))
        self.assertEqual(r.status_code, 503, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['code'], 'push_respins')
        self.assertEqual(len(impinse), 2, 'o singura reincercare')
        self.assertEqual(self.comituri_remote(), n + 2, 'doar cele doua comituri ale celuilalt scriitor')
        self.assertEqual(self.remote_continut(NOTA), FISIERE[NOTA])
        self.assertEqual(self.citeste_disc(NOTA), FISIERE[NOTA])
        self.asteapta_curat()
        # clientul isi pastreaza textul si retrimite: acum merge
        self.patch(obsidian, '_git', ORIGINAL_GIT)
        self.assertEqual(self.put(NOTA, 'nu ajunge\n', self.rev(NOTA)).status_code, 200)


class EsecuriGit(CuOglindaGit):

    def inlocuieste(self, cand, ridica=None, rezultat=None):
        """`obsidian._git` care, la comenzile unde `cand(args)` e adevarat, ridica `ridica` sau intoarce `rezultat`; restul merg real."""
        def fals(args, cwd=None, timeout=90):
            self.comenzi.append((list(args), timeout))
            if cand(args):
                if ridica is not None:
                    raise ridica
                return rezultat
            return ORIGINAL_GIT(args, cwd=cwd, timeout=timeout)
        self.patch(obsidian, '_git', fals)

    def verifica_503(self, r, cod):
        self.assertEqual(r.status_code, 503, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['code'], cod)
        self.assertEqual(self.citeste_disc(NOTA), FISIERE[NOTA])
        self.asteapta_curat()

    def test_timeout_la_fetch(self):
        self.inlocuieste(lambda a: 'fetch' in a, ridica=subprocess.TimeoutExpired('git', 8))
        self.verifica_503(self.put(NOTA, 'x\n', self.rev(NOTA)), 'timeout')

    def test_timeout_la_push_curata_oglinda(self):
        n = self.comituri_remote()
        self.inlocuieste(lambda a: 'push' in a, ridica=subprocess.TimeoutExpired('git', 8))
        self.verifica_503(self.put(NOTA, 'x\n', self.rev(NOTA)), 'timeout')
        self.assertEqual(self.comituri_remote(), n)
        self.assertEqual(g(self.vault, 'rev-list', '--count', 'HEAD'), '1', 'comitul nepus nu a ramas in oglinda')

    def test_comit_esuat_curata_oglinda(self):
        self.inlocuieste(lambda a: 'commit' in a, rezultat=(1, '', 'fatal: nu merge'))
        self.verifica_503(self.put(NOTA, 'x\n', self.rev(NOTA)), 'git_esuat')

    def test_git_lipsa_sau_ilizibil(self):
        self.inlocuieste(lambda a: 'fetch' in a, ridica=FileNotFoundError('git'))
        self.verifica_503(self.put(NOTA, 'x\n', self.rev(NOTA)), 'disc')

    def test_remote_inaccesibil_da_503_fara_sa_scrie(self):
        g(self.vault, 'remote', 'set-url', 'origin', os.path.join(self.bare, 'nu-exista'))
        self.verifica_503(self.put(NOTA, 'x\n', self.rev(NOTA)), 'git_esuat')

    def test_push_refuzat_de_server_nu_se_reincearca(self):
        hook = os.path.join(self.bare, 'hooks', 'pre-receive')
        with open(hook, 'w') as fh:
            fh.write('#!/bin/sh\necho "interzis"\nexit 1\n')
        os.chmod(hook, 0o755)
        impinse = self.urmareste_git()
        self.verifica_503(self.put(NOTA, 'x\n', self.rev(NOTA)), 'git_esuat')
        self.assertEqual(len(impinse), 1, '`[remote rejected]` nu e o cursa pierduta: nu se reia')

    def test_head_mutat_dupa_commit_nu_se_raporteaza_ca_succes(self):
        def muta_head(nr):
            g(self.vault, 'reset', '--hard', 'origin/main')       # un `vault-sync` intre commit si push

        self.urmareste_git(muta_head)
        r = self.put(NOTA, 'x\n', self.rev(NOTA))
        self.assertEqual(r.status_code, 503, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['code'], 'git_esuat')
        self.asteapta_curat()

    def test_credentialele_nu_ajung_in_raspuns_sau_in_log(self):
        g(self.vault, 'remote', 'set-url', 'origin', 'https://utilizator:JETON-SECRET@127.0.0.1:1/knowledge.git')
        with self.assertLogs('pif_dashboard', level='DEBUG') as jurnal:
            r = self.put(NOTA, 'x\n', self.rev(NOTA))
        self.assertEqual(r.status_code, 503, r.get_data(as_text=True))
        self.assertNotIn('JETON-SECRET', r.get_data(as_text=True))
        self.assertNotIn('JETON-SECRET', '\n'.join(jurnal.output))
        self.assertTrue(any('salvarea unei note a esuat' in l for l in jurnal.output), 'un rand de log pe cerere esuata')

    def test_bugetul_se_respecta(self):
        self.assertLess(vault.BUGET_SCRIERE_S + vault.CURATARE_S, 25)
        self.assertLessEqual(vault.ASTEPTARE_BLOCARE_S, vault.BUGET_SCRIERE_S)
        impinse = self.urmareste_git()
        self.assertEqual(self.put(NOTA, 'x\n', self.rev(NOTA)).status_code, 200)
        self.assertEqual(len(impinse), 1)
        for args, timeout in self.comenzi:
            self.assertLessEqual(timeout, max(vault.TIMEOUT_FETCH_S, vault.TIMEOUT_PUSH_S, vault.TIMEOUT_GIT_LOCAL_S), args)
            self.assertLessEqual(timeout, vault.BUGET_SCRIERE_S, args)
        self.assertEqual({a[0] for a, t in self.comenzi if a[0] in ('fetch', 'push')}, {'fetch', 'push'})

    def test_buget_epuizat_da_503_timeout_fara_sa_porneasca_git(self):
        self.patch(vault, 'BUGET_SCRIERE_S', 0)
        self.urmareste_git()
        r = self.put(NOTA, 'x\n', self.rev(NOTA))
        self.assertEqual((r.status_code, r.get_json()['code']), (503, 'timeout'))
        self.assertEqual(self.citeste_disc(NOTA), FISIERE[NOTA])


class LacatulOglinzii(CuOglindaGit):

    def tine_lacatul(self):
        """Alt PROCES tine flock-ul oglinzii (ca celalalt worker gunicorn). Intoarce procesul; se opreste la cleanup."""
        cod = ('import fcntl, os, sys, time\n'
               'fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT, 0o600)\n'
               'fcntl.flock(fd, fcntl.LOCK_EX)\n'
               'print("luat", flush=True)\n'
               'time.sleep(60)\n')
        p = subprocess.Popen([sys.executable, '-c', cod, os.path.join(self.vault, '.git', obsidian.NUME_BLOCARE_VAULT)],
                             stdout=subprocess.PIPE, text=True)
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        self.assertEqual(p.stdout.readline().strip(), 'luat')
        return p

    def test_lacat_ocupat_de_alt_proces_da_503_ocupat_fara_sa_atinga_nimic(self):
        self.patch(vault, 'ASTEPTARE_BLOCARE_S', 0.3)
        self.tine_lacatul()
        self.urmareste_git()
        t0 = time.monotonic()
        r = self.put(NOTA, 'x\n', self.rev(NOTA))
        self.assertEqual((r.status_code, r.get_json()['code']), (503, 'ocupat'), r.get_data(as_text=True))
        self.assertLess(time.monotonic() - t0, 3)
        self.assertEqual(self.comenzi, [], 'nicio comanda git fara lacat')
        self.assertEqual(self.citeste_disc(NOTA), FISIERE[NOTA])

    def test_dupa_ce_lacatul_se_elibereaza_salvarea_merge(self):
        p = self.tine_lacatul()
        self.patch(vault, 'ASTEPTARE_BLOCARE_S', 0.2)
        self.assertEqual(self.put(NOTA, 'x\n', self.rev(NOTA)).status_code, 503)
        p.kill()
        p.wait()
        self.assertEqual(self.put(NOTA, 'x\n', self.rev(NOTA)).status_code, 200)

    def test_lacatul_pe_fir_exclude_a_doua_scriere_din_acelasi_proces(self):
        with obsidian.blocare_vault(self.vault, 0) as luat:
            self.assertTrue(luat)
            with obsidian.blocare_vault(self.vault, 0) as al_doilea:
                self.assertFalse(al_doilea)
        with obsidian.blocare_vault(self.vault, 0) as iar:
            self.assertTrue(iar, 'lacatul se elibereaza la iesire')

    def test_sync_project_frontmatter_scrie_sub_acelasi_lacat(self):
        readme = 'wiki/job/projects/client-exemplu/proiect-exemplu/README.md'
        folder = 'wiki/job/projects/client-exemplu/proiect-exemplu'

        class Sincron:
            def __init__(self, target=None, **_k):
                self.target = target

            def start(self):
                self.target()

        n = self.comituri_remote()
        with mock.patch.object(obsidian.threading, 'Thread', Sincron):
            obsidian.sync_project_frontmatter(folder, {'status': 'finalizat'})
        self.assertEqual(self.comituri_remote(), n + 1, 'comitul de frontmatter ajunge in remote, ca inainte')
        self.assertIn(b'status: finalizat', self.remote_continut(readme))
        self.asteapta_curat()
        # cu lacatul tinut de alta scriere, frontmatter-ul asteapta si renunta
        self.patch(obsidian, 'FRONTMATTER_ASTEPTARE_S', 0.2)
        self.tine_lacatul()
        with mock.patch.object(obsidian.threading, 'Thread', Sincron):
            obsidian.sync_project_frontmatter(folder, {'status': 'pregatire'})
        self.assertEqual(self.comituri_remote(), n + 1)
        self.assertIn(b'status: finalizat', self.citeste_disc(readme))

    def test_reimprospatarea_oglinzii_nu_ruleaza_cat_o_scriere_tine_lacatul(self):
        class Sincron:
            def __init__(self, target=None, **_k):
                self.target = target

            def start(self):
                self.target()

        fetch = mock.Mock(return_value=(0, '', ''))
        self.patch(obsidian, '_fetch_vault', fetch)
        self.patch(obsidian, '_git', mock.Mock(return_value=(0, '', '')))
        marcaj = os.path.join(self.vault, '.git', 'FETCH_HEAD')
        if os.path.exists(marcaj):
            os.remove(marcaj)
        with mock.patch.object(obsidian.threading, 'Thread', Sincron):
            with obsidian.blocare_vault(self.vault, 0):
                obsidian._maybe_refresh_vault(self.vault)
            self.assertEqual(fetch.call_count, 0, 'oglinda o tine o scriere')
            self.assertFalse(obsidian._vault_refreshing)
            obsidian._maybe_refresh_vault(self.vault)
        self.assertEqual(fetch.call_count, 1, 'fara lacat tinut, reimprospatarea ruleaza ca inainte')


class CaiRefuzate(CuOglindaGit):

    def refuza(self, rel, status, cod=None, motiv=None, **cuv):
        n = self.comituri_remote()
        r = self.put(rel, 'continut nou\n', '0' * 64)
        self.assertEqual(r.status_code, status, '%s: %s' % (rel, r.get_data(as_text=True)))
        j = r.get_json()
        if cod:
            self.assertEqual(j['code'], cod, rel)
        if motiv:
            self.assertIn(motiv, j['error'], rel)
        self.assertEqual(self.comituri_remote(), n)
        self.asteapta_curat()
        return j

    def test_in_afara_zonelor_403_cu_motivul_in_cuvinte(self):
        for rel in ('references/privat.md', 'tools/x.md', 'README.md', 'raw/manual.md', 'Alt/folder/nota.md'):
            with self.subTest(rel=rel):
                self.refuza(rel, 403, 'nu_se_salveaza', 'wiki/, notes/, inbox/')
        self.assertEqual(self.citeste_disc('references/privat.md'), b'# Privat\n')
        self.assertEqual(self.citeste_disc('tools/x.md'), b'# Tool\n')

    def test_ascunse_si_iesiri_din_vault(self):
        for rel in ('.claude/regula.md', 'wiki/.ascuns/x.md', 'wiki/../tools/x.md', 'wiki/job/../../tools/x.md', './wiki/job/x.md'):
            with self.subTest(rel=rel):
                self.refuza(rel, 403, 'cale_refuzata')
        for rel in ('/etc/passwd.md', 'C:/Windows/x.md', '', 'wiki/a\x01.md'):
            with self.subTest(rel=rel):
                self.refuza(rel, 400)

    def test_alt_tip_decat_md(self):
        for rel in (FAM + 'imagine.png', FAM, 'wiki', 'wiki/job/familie-exemplu/note.txt', FAM + 'note.MD.bak'):
            with self.subTest(rel=rel):
                self.refuza(rel, 403, 'nu_se_salveaza')

    def test_tabele_generate_si_note_generate(self):
        for rel in (FAM + 'fault-codes.md', FAM + 'parameters.md', FAM + 'compilat.md', 'wiki/job/meta/registru.md', 'wiki/job/meta/harta.md'):
            with self.subTest(rel=rel):
                j = self.refuza(rel, 403, 'nu_se_salveaza')
                self.assertTrue('generat' in j['error'], j['error'])
        self.assertEqual(self.put(FAM + 'field-notes.md', 'x\n', self.rev(FAM + 'field-notes.md')).status_code, 200,
                         'o nota care doar trimite la un tabel generat se salveaza')
        self.assertEqual(self.put(FAM + 'scris-de-claude.md', 'x\n', self.rev(FAM + 'scris-de-claude.md')).status_code, 200,
                         '`generated: {by: claude/...}` spune cine a scris nota, nu ca e regenerata')

    def test_o_nota_care_a_devenit_generata_in_remote_nu_se_salveaza(self):
        self.alt_scrie(NOTA, b'# Nota\n\n> Generat de tools/gen.py; nu edita manual.\n')
        n = self.comituri_remote()
        r = self.put(NOTA, 'x\n', self.rev(NOTA))
        self.assertEqual((r.status_code, r.get_json()['code']), (403, 'nu_se_salveaza'), r.get_data(as_text=True))
        self.assertEqual(self.comituri_remote(), n)
        self.asteapta_curat()

    def test_legatura_simbolica_si_nota_ilizibila(self):
        self.refuza(FAM + 'legatura.md', 403, 'nu_se_salveaza', 'wiki/, notes/, inbox/')      # urmarita de git, dar duce in tools/
        os.symlink('note.md', os.path.join(self.vault, 'wiki', 'job', 'familie-exemplu', 'leg-interna.md'))
        self.refuza(FAM + 'leg-interna.md', 403, 'nu_se_salveaza', 'legatura simbolica')      # ramane in zona, tot nu se scrie prin ea
        self.refuza(FAM + 'latin1.md', 403, 'nu_se_salveaza', 'UTF-8')

    def test_note_noi_nu_se_creeaza(self):
        for rel in (FAM + 'noua.md', 'inbox/noua.md', 'notes/folder-nou/noua.md'):
            with self.subTest(rel=rel):
                self.refuza(rel, 404, 'nu_exista')
                self.assertFalse(os.path.exists(os.path.join(self.vault, *rel.split('/'))))

    def test_un_md_nemarcat_in_git_nu_se_salveaza(self):
        cale = os.path.join(self.vault, 'wiki', 'job', 'familie-exemplu', 'necomisa.md')
        with open(cale, 'w') as fh:
            fh.write('# Necomisa\n')
        j = self.refuza(FAM + 'necomisa.md', 404, 'nu_exista')
        self.assertIn('nu exista', j['error'])
        with open(cale) as fh:
            self.assertEqual(fh.read(), '# Necomisa\n', 'fisierul din oglinda ramane neatins')


class CorpulCererii(CuOglindaGit):

    def corp_gresit(self, corp, status, cod, **kw):
        r = self.client.put('/api/vault/note', json=corp, headers=self.bearer(FULL), **kw)
        self.assertEqual(r.status_code, status, '%r: %s' % (corp, r.get_data(as_text=True)))
        self.assertEqual(r.get_json()['code'], cod)
        self.asteapta_curat()

    def test_chei_necunoscute_lipsa_si_tipuri_gresite(self):
        ok = {'path': NOTA, 'content': 'x\n', 'base': self.rev(NOTA)}
        self.corp_gresit(dict(ok, extra=1), 400, 'camp_necunoscut')
        self.corp_gresit(dict(ok, mod='x'), 400, 'camp_necunoscut')
        for camp in ('path', 'content', 'base'):
            self.corp_gresit({k: v for k, v in ok.items() if k != camp}, 400, 'camp_invalid')
            for rau in (None, 5, True, ['x'], {'a': 1}):
                self.corp_gresit(dict(ok, **{camp: rau}), 400, 'camp_invalid')
        for corp in ([], 'x', 5, None):
            self.corp_gresit(corp, 400, 'corp_invalid')
        r = self.client.put('/api/vault/note', data='nu e json', content_type='application/json', headers=self.bearer(FULL))
        self.assertEqual((r.status_code, r.get_json()['code']), (400, 'corp_invalid'))

    def test_base_trebuie_sa_fie_sha256_hex(self):
        for rau in ('', 'abc', 'g' * 64, self.rev(NOTA).upper(), self.rev(NOTA) + '0', ' ' + self.rev(NOTA)):
            with self.subTest(base=rau):
                self.corp_gresit({'path': NOTA, 'content': 'x\n', 'base': rau}, 400, 'base_invalid')

    def test_nul_si_surogate(self):
        base = self.rev(NOTA)
        self.corp_gresit({'path': NOTA, 'content': 'a\x00b\n', 'base': base}, 400, 'nul')
        self.corp_gresit({'path': NOTA + '\x00', 'content': 'x\n', 'base': base}, 400, 'nul')
        r = self.client.put('/api/vault/note', data='{"path": "%s", "content": "a\\ud800b", "base": "%s"}' % (NOTA, base),
                            content_type='application/json', headers=self.bearer(FULL))
        self.assertEqual((r.status_code, r.get_json()['code']), (400, 'text_invalid'))
        self.asteapta_curat()

    def test_peste_1_mib_413_si_exact_1_mib_trece(self):
        base = self.rev(NOTA)
        self.corp_gresit({'path': NOTA, 'content': 'a' * (1024 * 1024), 'base': base}, 413, 'nota_prea_mare')      # + newline final = 1 MiB + 1
        self.corp_gresit({'path': NOTA, 'content': 'ă' * (600 * 1024), 'base': base}, 413, 'nota_prea_mare')        # octeti, nu caractere
        r = self.put(NOTA, 'a' * (1024 * 1024 - 1), base)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(len(self.remote_continut(NOTA)), 1024 * 1024)
        # o nota de peste 1 MiB nu se mai poate salva (nici nu se anunta `editable`)
        self.patch(obsidian, 'MAX_NOTA_EDITARE', 1024)
        self.assertIs(self.get(NOTA).get_json()['editable'], False)

    def test_corp_enorm_413_fara_sa_citeasca_totul(self):
        r = self.client.put('/api/vault/note', data=b'{"path": "' + b'a' * (vault.MAX_CORP_NOTA + 10) + b'"}',
                            content_type='application/json', headers=self.bearer(FULL))
        self.assertEqual((r.status_code, r.get_json()['code']), (413, 'corp_prea_mare'))

    def test_vault_neconfigurat(self):
        from utils import set_app_setting
        set_app_setting('obsidian_vault_path', os.path.join(self.vault, 'nu-exista'))
        r = self.put(NOTA, 'x\n', '0' * 64)
        self.assertEqual((r.status_code, r.get_json()['code']), (400, 'vault_neconfigurat'))

    def test_oglinda_fara_git(self):
        import shutil
        shutil.rmtree(os.path.join(self.vault, '.git'))
        r = self.put(NOTA, 'x\n', self.rev(NOTA))
        self.assertEqual((r.status_code, r.get_json()['code']), (503, 'fara_git'))


class DispozitivulNuSalveaza(CuOglindaGit):

    def test_regula_de_prefix_il_opreste_si_nu_exista_exceptie(self):
        from utils import DEVICE_TOKEN_WRITE_EXCEPTIONS, device_token_denied
        for metoda in ('PUT', 'POST', 'PATCH', 'DELETE'):
            self.assertTrue(device_token_denied(metoda, '/api/vault/note'), metoda)
        self.assertFalse(device_token_denied('GET', '/api/vault/note'))
        self.assertNotIn('/api/vault/note', DEVICE_TOKEN_WRITE_EXCEPTIONS)
        self.assertEqual(DEVICE_TOKEN_WRITE_EXCEPTIONS, {'/api/vault/recent': 'PUT', '/api/vault/nota-teren': 'POST'})

    def test_put_cu_tokenul_de_dispozitiv_da_401_si_nu_scrie_nimic(self):
        self.urmareste_git()
        n = self.comituri_remote()
        r = self.put(NOTA, 'furat\n', self.rev(NOTA), token=DEVICE)
        self.assertEqual(r.status_code, 401, r.get_data(as_text=True))
        self.assertEqual(self.comenzi, [], 'nicio comanda git')
        self.assertEqual(self.citeste_disc(NOTA), FISIERE[NOTA])
        self.assertEqual(self.comituri_remote(), n)
        self.asteapta_curat()

    def test_fara_token_401(self):
        r = self.put(NOTA, 'x\n', self.rev(NOTA), token=None)
        self.assertEqual(r.status_code, 401)
        self.assertEqual(self.citeste_disc(NOTA), FISIERE[NOTA])

    def test_token_gresit_401(self):
        r = self.put(NOTA, 'x\n', self.rev(NOTA), token='nu-e-tokenul')
        self.assertEqual(r.status_code, 401)

    def test_plasa_a_doua_in_ruta(self):
        with mock.patch.object(vault, '_este_dispozitiv', return_value=True):
            r = self.put(NOTA, 'x\n', self.rev(NOTA))
        self.assertEqual((r.status_code, r.get_json()['code']), (403, 'doar_citire'))
        self.assertEqual(self.citeste_disc(NOTA), FISIERE[NOTA])


if __name__ == '__main__':
    unittest.main()
