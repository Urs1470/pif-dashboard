"""Cititorul de vault din Torqa (`blueprints/vault.py`) si lista de excluderi a tokenului de dispozitiv.

Pazite aici, toate tacute daca se strica:
  - dispozitivul nu citeste ce e pe lista de excluderi (`references/vault-exclude.txt`) pe NICIUNA dintre rute (arbore,
    nota, cautare, termen, link, fisier), pe cale reala si inainte de `isfile` (403 inainte de 404); sesiunea si tokenul de
    masina citesc tot;
  - semnatura: valida, expirata, alterata, cu alta cale/sursa/varianta; scope-ul emitentului ramane in ea;
  - `/vault-file/` raspunde 206 la Range, fara limita de cereri, fara cookie nou;
  - dispozitivul doar citeste;
  - documentele Office: conversie cu `soffice` simulat, un singur proces odata, cache pe sha256, 501 fara `soffice`;
  - atasamentele asistentului se deschid prin aceleasi rute, cu accesul de azi (si dispozitivul).
Subprocesele (vaultq, kb.py, soffice) sunt simulate; `git` e real (un depozit de proba intr-un director temporar).
"""

import hashlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import time
import unittest
import zipfile
from unittest import mock
from xml.etree import ElementTree

from _aplicatia import CuAplicatia, DEVICE, FULL, zip_cu
from _baza import Test

from blueprints import asistent, obsidian, vault

PDF = b'%PDF-1.4\n' + bytes(range(256)) * 40 + b'\n%%EOF\n'          # 10 KB
EXT_DOCX = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
DOCX = zip_cu(('[Content_Types].xml', '<Types/>'), ('word/document.xml', '<w:document/>'))
LISTA = ('# lista de proba\n'
         '# folder\n'
         'wiki/personal/\n'
         'references/privat.md\n'
         'raw/clienti/\n'
         '\n'
         'Sectiune-fara-slash\n')

def rand_manifest(path, **camp):
    return {'path': path, 'size': camp.pop('size', 100), 'kind': path.rsplit('.', 1)[-1], 'pages': camp.pop('pages', None),
            'doc': camp.pop('doc', None), 'rev': camp.pop('rev', None), **camp}


MANIFEST = '\n'.join(json.dumps(r) for r in (
    rand_manifest('manual.pdf', size=len(PDF), pages=14, doc='3AUA0000231852', rev='F'),
    rand_manifest('sub/doc.pdf', pages=3), rand_manifest('sub/foto.jpg'),
    rand_manifest('fam/a.pdf', pages=10, doc='D-A', rev='B'), rand_manifest('fam/b.pdf', pages=20),
    rand_manifest('fam/sub/c.pdf', pages=5),
    rand_manifest('clienti/secret.pdf', pages=2), rand_manifest('clienti/plan.docx'),
    rand_manifest('legatura.pdf', pages=2),                          # legatura simbolica spre clienti/secret.pdf (adaugata la setup)
    rand_manifest('.ascuns/x.pdf'), rand_manifest('lipsa.pdf', pages=1), rand_manifest('desen.dwg'),
)) + '\n'

NOTE = {
    'references/data/raw-manifest.jsonl': MANIFEST,
    'wiki/personal/foto.png': b'\x89PNG\r\n\x1a\n' + b'1' * 50,
    'tools/diagrama.png': b'\x89PNG\r\n\x1a\n' + b'2' * 50,
    'wiki/job/a.md': '# Titlu A\ncorp a\n',
    'wiki/job/front.md': '---\ntitle: ignorat\n---\n\nintro\n## Al doilea titlu ##\nrest\n',
    'wiki/job/fara-titlu.md': 'doar text, fara heading\n',
    'wiki/personal/secret.md': '# Secret\nSECRET-CONTINUT\n',
    'references/privat.md': '# Privat\n',
    'references/vault-exclude.txt': LISTA,
    'Sectiune-fara-slash/n.md': '# Sub un folder fara slash la regula\n',
    'tools/x.md': '# Tool\n',
    'tools/script.py': 'print(1)\n',                                # minimul din cod exclude tools/ pentru dispozitiv
    '.claude/regula.md': '# Regula\n',
    'wiki/job/poza.png': b'\x89PNG\r\n\x1a\n' + b'0' * 100,
    'wiki/job/desen.svg': b'<svg xmlns="http://www.w3.org/2000/svg"/>',
    'wiki/job/raport.docx': DOCX,
    'wiki/job/note.txt': 'o nota text, nu .md\n',
    'wiki/job/pagina.html': '<html><script>alert(1)</script></html>',
    'wiki/job/program.exe': b'MZ\x90\x00' + b'3' * 20,
    'wiki/job/arhiva.zip': b'PK\x03\x04' + b'4' * 20,
    'wiki/job/Makefile': 'all:\n\ttrue\n',                         # fara extensie
    'wiki/job/.ascuns.txt': 'ascuns',                               # componenta ascunsa: nu se listeaza si nu se serveste
    'wiki/personal/jurnal.json': '{"secret": true}',                # un tip nou, in folderul exclus pentru dispozitiv
}
RAW = {                                     # folderul „Insync”, in afara oglinzii: `raw/` e o legatura spre el
    'manual.pdf': PDF, 'sub/foto.jpg': b'\xff\xd8\xff' + b'0' * 20, 'fam/a.pdf': PDF, 'fam/b.pdf': PDF, 'fam/sub/c.pdf': PDF,
    'desen.dwg': b'AC1015',
    'mail-attachments/nou.xlsx': b'PK-nou',                         # pe disc, dar nu in manifest
    'clienti/notite.txt': 'notite de client\n',                     # un tip nou, in folderul exclus pentru dispozitiv
    'sub/doc.pdf': PDF,
    'clienti/secret.pdf': PDF,
    'clienti/plan.docx': DOCX,
    '.ascuns/x.pdf': PDF,
}


def scrie(baza, rel, continut):
    cale = os.path.join(baza, *rel.split('/'))
    os.makedirs(os.path.dirname(cale), exist_ok=True)
    with open(cale, 'wb') as fh:
        fh.write(continut if isinstance(continut, bytes) else continut.encode('utf-8'))
    return cale


def git(vault, *args):
    r = subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', '-c', 'commit.gpgsign=false', *args],
                       cwd=vault, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def vault_de_proba(radacina):
    """(oglinda, folderul Insync). Oglinda e un depozit git cu NOTE urmarite; `raw` e o legatura (neurmarita) spre Insync."""
    oglinda = os.path.join(radacina, 'oglinda')
    insync = os.path.join(radacina, 'insync')
    os.makedirs(oglinda)
    for rel, c in NOTE.items():
        scrie(oglinda, rel, c)
    for rel, c in RAW.items():
        scrie(insync, rel, c)
    afara = scrie(radacina, 'afara/scapa.pdf', PDF)
    try:
        os.symlink(insync, os.path.join(oglinda, 'raw'))
        os.symlink(os.path.join(insync, 'clienti', 'secret.pdf'), os.path.join(insync, 'legatura.pdf'))
        os.symlink(afara, os.path.join(oglinda, 'wiki', 'job', 'scapa.pdf'))                       # iese din oglinda si din raw
        os.symlink(os.path.join(oglinda, 'wiki', 'personal', 'secret.md'), os.path.join(oglinda, 'wiki', 'job', 'leg.md'))
        os.symlink(os.path.join(insync, 'clienti', 'secret.pdf'), os.path.join(oglinda, 'wiki', 'job', 'spre-raw.pdf'))
    except (OSError, NotImplementedError):
        raise unittest.SkipTest('legaturile simbolice cer drepturi pe masina asta')
    git(oglinda, 'init', '-q')
    urmarite = [r for r in NOTE] + ['wiki/job/leg.md']
    git(oglinda, 'add', '--', *urmarite)
    git(oglinda, 'commit', '-q', '-m', 'proba')
    return oglinda, insync


def reseteaza_lista():
    obsidian._exclude_cache.update(vault=None, sig=None, reguli=(), vazut=0.0)


# =============================================================== lista de excluderi (fara aplicatie)

class ListaDeExcluderi(Test):

    def setUp(self):
        self.radacina = tempfile.mkdtemp(prefix='pif-excl-')
        self.addCleanup(__import__('shutil').rmtree, self.radacina, True)
        reseteaza_lista()

    def lista(self, text):
        scrie(self.radacina, 'references/vault-exclude.txt', text)

    def test_parsarea_ignora_comentarii_goluri_si_cai_periculoase(self):
        reguli = obsidian._parseaza_reguli('# c\n\n  wiki/a/  \n./b.md\nc\\d\\\n../x\na/./b\n   # comentariu cu indentare\n')
        self.assertEqual(reguli, ('wiki/a', 'b.md', 'c/d'))

    def test_diez_in_mijlocul_unei_reguli_face_parte_din_nume(self):
        # `raw/clienti/Plan #3/` taiat la `#` ar fi dat `raw/clienti/plan`: o excludere care nu exclude ce voia Ion.
        self.assertEqual(obsidian._parseaza_reguli('raw/clienti/Plan #3/\nf.md # nu e comentariu\n'),
                         ('raw/clienti/plan #3', 'f.md # nu e comentariu'))
        self.lista('raw/clienti/Plan #3/\n')
        e = obsidian._filtru_exclus(self.radacina)
        self.assertTrue(e('raw/clienti/Plan #3/x.pdf'))
        self.assertFalse(e('raw/clienti/plan/x.pdf'))

    def test_bom_la_inceputul_fisierului_nu_strica_prima_regula(self):
        cale = os.path.join(self.radacina, 'references', 'vault-exclude.txt')
        os.makedirs(os.path.dirname(cale))
        with open(cale, 'wb') as fh:
            fh.write(b'\xef\xbb\xbfwiki/personal/\nraw/clienti/\n')
        e = obsidian._filtru_exclus(self.radacina)
        self.assertTrue(e('wiki/personal/secret.md'), 'prima regula, cu BOM in fata')
        self.assertTrue(e('raw/clienti/x.pdf'))

    def test_regulile_cu_glob_exclud_folderul_literal_si_avertizeaza(self):
        with self.assertLogs('pif_dashboard', 'WARNING') as jurnal:
            reguli = obsidian._parseaza_reguli('raw/clienti/*\nwiki/*/privat.md\n*.pdf\nfisier?.md\nA[1]/x.md\nnormal/\n')
        self.assertEqual(reguli, ('raw/clienti', 'wiki', 'normal'),
                         '`*.pdf`, `fisier?.md` si `A[1]/x.md` n-au folder literal: ignorate, cu avertisment')
        mesaje = '\n'.join(jurnal.output)
        for regula in ('raw/clienti/*', '*.pdf', 'fisier?.md', 'A[1]/x.md'):
            self.assertIn(regula, mesaje)
        self.assertIn('se ignora', mesaje)
        self.assertIn("se exclude 'raw/clienti'", mesaje)

    def test_fara_fisier_se_aplica_doar_minimul(self):
        e = obsidian._filtru_exclus(self.radacina)
        for rel in ('tools/x.md', '.claude/a.md', '.git/config', 'wiki/.ascuns/a.md', '.env', 'wiki/../x.md', '',
                    'references/vault-exclude.txt', 'Tools/X.md'):
            self.assertTrue(e(rel), rel)
        for rel in ('wiki/job/a.md', 'raw/manual.pdf', 'toolset/a.md', 'wiki/tools/a.md'):
            self.assertFalse(e(rel), rel)

    def test_cu_fisier_regulile_se_adauga_la_minim(self):
        self.lista(LISTA)
        e = obsidian._filtru_exclus(self.radacina)
        self.assertTrue(e('wiki/personal/secret.md'))
        self.assertTrue(e('WIKI/Personal/x.md'), 'majusculele nu conteaza')
        self.assertTrue(e('references/privat.md'))
        self.assertTrue(e('raw/clienti/x/y.pdf'))
        self.assertTrue(e('Sectiune-fara-slash/n.md'), 'o regula fara slash exclude si ce e sub ea')
        self.assertTrue(e('Sectiune-fara-slash'))
        self.assertTrue(e('tools/x.md'), 'minimul ramane')
        self.assertFalse(e('wiki/personal-vecin/x.md'), 'un frate cu acelasi prefix nu trece pe lista')
        self.assertFalse(e('wiki/job/a.md'))

    def test_un_fisier_gol_nu_deschide_nimic_in_plus(self):
        self.lista('')
        e = obsidian._filtru_exclus(self.radacina)
        self.assertTrue(e('tools/x.md'))
        self.assertTrue(e('.git/HEAD'))

    def test_cache_dupa_mtime_si_marime(self):
        cale = scrie(self.radacina, 'references/vault-exclude.txt', 'a/\n')
        self.assertTrue(obsidian._filtru_exclus(self.radacina)('a/x.md'))
        with mock.patch.object(obsidian, '_parseaza_reguli', wraps=obsidian._parseaza_reguli) as parseaza:
            obsidian._filtru_exclus(self.radacina)('a/x.md')
            self.assertEqual(parseaza.call_count, 0, 'fisier neschimbat: din cache')
            scrie(self.radacina, 'references/vault-exclude.txt', 'b/\n')
            os.utime(cale, ns=(1, 1))                                     # alt mtime chiar daca marimea ramane
            e = obsidian._filtru_exclus(self.radacina)
            self.assertEqual(parseaza.call_count, 1)
        self.assertTrue(e('b/x.md'))
        self.assertFalse(e('a/x.md'))

    def test_fisierul_care_dispare_o_clipa_nu_deschide_caile(self):
        cale = scrie(self.radacina, 'references/vault-exclude.txt', 'a/\n')
        self.assertTrue(obsidian._filtru_exclus(self.radacina)('a/x.md'))
        os.remove(cale)                                                   # git reset --hard: lipsa de o clipa
        self.assertTrue(obsidian._filtru_exclus(self.radacina)('a/x.md'), 'tinuta din lista veche')
        obsidian._exclude_cache['vazut'] -= obsidian._EXCLUDE_GRATIE_S + 1
        self.assertFalse(obsidian._filtru_exclus(self.radacina)('a/x.md'), 'dupa gratie: doar minimul')

    def test_fisier_existent_dar_necitibil_exclude_tot(self):
        os.makedirs(os.path.join(self.radacina, 'references', 'vault-exclude.txt'))        # open() pe director: OSError
        e = obsidian._filtru_exclus(self.radacina)
        self.assertTrue(e('wiki/job/a.md'))
        self.assertTrue(e('README.md'))

    def test_legatura_care_scoate_lista_din_oglinda_nu_e_lista(self):
        afara = scrie(self.radacina, 'afara/lista.txt', 'wiki/\n')
        os.makedirs(os.path.join(self.radacina, 'oglinda', 'references'))
        try:
            os.symlink(afara, os.path.join(self.radacina, 'oglinda', 'references', 'vault-exclude.txt'))
        except (OSError, NotImplementedError):
            self.skipTest('legaturile simbolice cer drepturi pe masina asta')
        e = obsidian._filtru_exclus(os.path.join(self.radacina, 'oglinda'))
        self.assertFalse(e('wiki/a.md'), 'lista de afara nu se citeste')


# =============================================================== rutele

class CuOglinda(CuAplicatia):

    def setUp(self):
        super().setUp()
        self.patch(self.app_module, 'RATE_LIMIT', 100000)
        self.radacina = self.dir_temp()
        self.vault, self.insync = vault_de_proba(self.radacina)
        from utils import set_app_setting
        set_app_setting('obsidian_vault_path', self.vault)
        reseteaza_lista()
        vault._tree_cache.update(vault=None, commit=None, notes=None)
        self.refresh = mock.Mock()
        self.patch(vault, '_maybe_refresh_vault', self.refresh)

    def get(self, cale, token=DEVICE, **kw):
        h = self.bearer(token) if token else {}
        r = self.client.get(cale, headers={**h, **kw.pop('headers', {})}, **kw)
        r.get_data()
        r.close()
        return r

    def link(self, path, token=DEVICE, **extra):
        return self.get('/api/vault/link', token=token, query_string={'path': path, **extra})


class Excluderi(CuOglinda):

    def test_nota_exclusa_da_403_dispozitivului_si_200_celorlalti(self):
        for rel in ('wiki/personal/secret.md', 'references/privat.md', 'Sectiune-fara-slash/n.md', 'tools/x.md',
                    '.claude/regula.md'):
            ruta = '/api/vault/note'
            with self.subTest(rel=rel, ruta=ruta):
                r = self.get(ruta, query_string={'path': rel})
                self.assertEqual(r.status_code, 403, r.get_data(as_text=True))
                self.assertNotIn('SECRET-CONTINUT', r.get_data(as_text=True))
                self.assertEqual(r.get_json()['code'], 'exclus')
                self.assertEqual(self.get(ruta, token=FULL, query_string={'path': rel}).status_code, 200)

    def test_sesiunea_citeste_tot_nefiltrat(self):
        self.assertEqual(self.login().status_code, 200)
        for rel in ('wiki/personal/secret.md', 'tools/x.md', '.claude/regula.md'):
            r = self.client.get('/api/vault/note', query_string={'path': rel})
            self.assertEqual(r.status_code, 200, rel)
        arbore = self.client.get('/api/vault/tree').get_json()
        self.assertIn('wiki/personal/secret.md', {n['path'] for n in arbore['notes']})
        self.assertIn('tools/x.md', {n['path'] for n in arbore['notes']})

    def test_403_vine_inainte_de_404(self):
        # Exclusa si inexistenta: 403, la fel ca cea existenta. Neexclusa si inexistenta: 404.
        self.assertEqual(self.get('/api/vault/note', query_string={'path': 'wiki/personal/nu-exista.md'}).status_code, 403)
        self.assertEqual(self.get('/api/vault/note', query_string={'path': 'wiki/job/nu-exista.md'}).status_code, 404)
        self.assertEqual(self.link('raw/clienti/nu-exista.pdf').status_code, 403)
        self.assertEqual(self.link('raw/nu-exista.pdf').status_code, 404)
        self.assertEqual(self.get('/vault-file/raw/clienti/nu-exista.pdf').status_code, 403)
        self.assertEqual(self.get('/vault-file/raw/nu-exista.pdf').status_code, 404)

    def test_puncte_si_cai_cu_forme_diferite(self):
        for rel in ('wiki/job/../personal/secret.md', 'wiki\\personal\\secret.md', '/wiki/personal/secret.md',
                    'wiki/personal/./secret.md', 'WIKI/PERSONAL/secret.md'):
            with self.subTest(rel=rel):
                self.assertIn(self.get('/api/vault/note', query_string={'path': rel}).status_code, (403, 404))
                self.assertNotIn('SECRET-CONTINUT',
                                 self.get('/api/vault/note', query_string={'path': rel}).get_data(as_text=True))
        # iesirea din oglinda: 404, ca la nota existenta dinainte
        self.assertEqual(self.get('/api/vault/note', query_string={'path': '../afara/x.md'}).status_code, 404)

    def test_legatura_din_oglinda_spre_o_nota_exclusa_nu_trece(self):
        self.assertEqual(self.get('/api/vault/note', query_string={'path': 'wiki/job/leg.md'}).status_code, 403)
        self.assertEqual(self.get('/api/vault/note', token=FULL, query_string={'path': 'wiki/job/leg.md'}).status_code, 200)

    def test_arborele_dispozitivului_nu_are_nimic_exclus(self):
        arbore = self.get('/api/vault/tree').get_json()
        cai = {n['path'] for n in arbore['notes']}
        self.assertIn('wiki/job/a.md', cai)
        for exclusa in ('wiki/personal/secret.md', 'references/privat.md', 'Sectiune-fara-slash/n.md', 'tools/x.md',
                        '.claude/regula.md', 'wiki/job/leg.md'):
            self.assertNotIn(exclusa, cai)
        plin = self.get('/api/vault/tree', token=FULL).get_json()
        self.assertEqual(plin['count'] - arbore['count'], 5, 'secret, privat, Sectiune, tools, .claude')

    def test_dispozitivul_nu_vede_in_cautare_ce_e_exclus(self):
        iesire = (' [personal] Secret\n    wiki/personal/secret.md:1\n    # >>Secret<<\n\n'
                  ' [job] Titlu A\n    wiki/job/a.md:1\n    # >>Titlu<< A\n')
        with mock.patch.object(vault, '_ruleaza_script', return_value=(0, iesire, '')):
            d = self.get('/api/vault/search', query_string={'q': 'secret'}).get_json()
            f = self.get('/api/vault/search', token=FULL, query_string={'q': 'secret'}).get_json()
        self.assertEqual([r['path'] for r in d['results']], ['wiki/job/a.md'])
        self.assertEqual([r['path'] for r in f['results']], ['wiki/personal/secret.md', 'wiki/job/a.md'])

    def test_cautarea_aplica_excluderile_si_pe_calea_reala_a_unei_legaturi(self):
        # `wiki/job/leg.md` e o legatura simbolica spre `wiki/personal/secret.md` (exclus); vaultq indexeaza legaturile prin os.walk.
        iesire = (' [job] Leg\n    wiki/job/leg.md:1\n    # >>Secret<<\n\n [job] Titlu A\n    wiki/job/a.md:1\n    # >>Titlu<< A\n'
                  ' [job] Scapa\n    wiki/job/scapa.pdf:1\n    x\n')
        with mock.patch.object(vault, '_ruleaza_script', return_value=(0, iesire, '')):
            d = self.get('/api/vault/search', query_string={'q': 'secret'}).get_json()
            f = self.get('/api/vault/search', token=FULL, query_string={'q': 'secret'}).get_json()
        self.assertEqual([r['path'] for r in d['results']], ['wiki/job/a.md'], 'legatura spre exclus si cea care iese din oglinda dispar')
        self.assertEqual([r['path'] for r in f['results']], ['wiki/job/leg.md', 'wiki/job/a.md', 'wiki/job/scapa.pdf'])

    def test_termenul_aplica_excluderile_si_pe_calea_reala_a_unei_legaturi(self):
        date = {'nodes': [{'path': 'legatura.pdf', 'page': 1, 'title': 'T', 'trail': [], 'summary': 's'},
                          {'path': 'manual.pdf', 'page': 2, 'title': 'T', 'trail': [], 'summary': 's'}], 'claims': [], 'pages': []}
        with mock.patch.object(vault, '_ruleaza_script', return_value=(0, json.dumps(date), '')):
            d = self.get('/api/vault/term', query_string={'q': 'x', 'family': 'abb-acs880'}).get_json()
            f = self.get('/api/vault/term', token=FULL, query_string={'q': 'x', 'family': 'abb-acs880'}).get_json()
        self.assertEqual([r['pdf'] for r in d['results']], ['raw/manual.pdf'])
        self.assertEqual([r['pdf'] for r in f['results']], ['raw/legatura.pdf', 'raw/manual.pdf'])

    def test_dispozitivul_nu_vede_in_termen_ce_e_exclus(self):
        date = {'claims': [{'path': 'clienti/secret.pdf', 'page': 3, 'key': 'p1', 'fields': {}, 'usable': True}],
                'nodes': [{'path': 'clienti/secret.pdf', 'page': 2, 'title': 'T', 'trail': [], 'summary': 's'},
                          {'path': 'manual.pdf', 'page': 2, 'title': 'T', 'trail': ['a'], 'summary': 's'}],
                'pages': []}
        import json
        with mock.patch.object(vault, '_ruleaza_script', return_value=(0, json.dumps(date), '')):
            d = self.get('/api/vault/term', query_string={'q': 'x', 'family': 'abb-acs880'}).get_json()
            f = self.get('/api/vault/term', token=FULL, query_string={'q': 'x', 'family': 'abb-acs880'}).get_json()
        self.assertEqual([r['pdf'] for r in d['results']], ['raw/manual.pdf'])
        self.assertEqual(len(f['results']), 3)

    def test_fisierul_exclus_da_403_cu_toate_felurile_de_acces(self):
        # link (dispozitiv), cale directa cu Bearer de dispozitiv; legaturi spre raw/ exclus
        for rel in ('raw/clienti/secret.pdf', 'raw/clienti/plan.docx', 'wiki/job/spre-raw.pdf'):
            with self.subTest(rel=rel):
                self.assertEqual(self.link(rel).status_code, 403)
                self.assertEqual(self.get('/vault-file/' + rel).status_code, 403)
                self.assertEqual(self.get('/vault-file/' + rel, token=FULL).status_code, 200)
                self.assertEqual(self.link(rel, token=FULL).status_code, 200)

    def test_semnatura_emisa_unui_dispozitiv_poarta_excluderile(self):
        exp = int(time.time()) + 600
        with self.app_module.app.app_context():
            s_d = vault._semneaza('d', 'vault', '', exp, 'raw/clienti/secret.pdf')
            s_f = vault._semneaza('f', 'vault', '', exp, 'raw/clienti/secret.pdf')
        self.assertEqual(self.get('/vault-file/raw/clienti/secret.pdf', token=None,
                                  query_string={'e': exp, 's': s_d}).status_code, 403)
        self.assertEqual(self.get('/vault-file/raw/clienti/secret.pdf', token=None,
                                  query_string={'e': exp, 's': s_f}).status_code, 200)

    def test_lista_se_citeste_din_oglinda_la_fiecare_schimbare(self):
        scrie(self.vault, 'references/vault-exclude.txt', 'wiki/job/\n')
        cale = os.path.join(self.vault, 'references', 'vault-exclude.txt')
        os.utime(cale, ns=(5, 5))
        self.assertEqual(self.get('/api/vault/note', query_string={'path': 'wiki/job/a.md'}).status_code, 403)
        self.assertEqual(self.get('/api/vault/note', query_string={'path': 'wiki/personal/secret.md'}).status_code, 200)


class Arbore(CuOglinda):

    def test_titluri_marimi_si_data(self):
        note = {n['path']: n for n in self.get('/api/vault/tree').get_json()['notes']}
        self.assertEqual(note['wiki/job/a.md']['title'], 'Titlu A')
        self.assertEqual(note['wiki/job/front.md']['title'], 'Al doilea titlu', 'dupa frontmatter, fara # de la coada')
        self.assertEqual(note['wiki/job/fara-titlu.md']['title'], 'fara-titlu')
        self.assertEqual(note['wiki/job/a.md']['size'], len(NOTE['wiki/job/a.md']))
        self.assertGreater(note['wiki/job/a.md']['mtime'], 0)
        self.assertEqual(set(note['wiki/job/a.md']), {'path', 'title', 'size', 'mtime'})

    def test_files_listeaza_orice_fisier_urmarit_de_git_in_afara_de_md(self):
        j = self.get('/api/vault/tree', token=FULL).get_json()
        fisiere = {f['path']: f for f in j['files']}
        self.assertEqual(j['file_count'], len(j['files']))
        self.assertEqual(set(fisiere), {'wiki/job/poza.png', 'wiki/job/desen.svg', 'wiki/job/raport.docx',
                                         'wiki/personal/foto.png', 'tools/diagrama.png', 'tools/script.py',
                                         'wiki/job/note.txt', 'wiki/job/pagina.html', 'wiki/job/program.exe', 'wiki/job/arhiva.zip',
                                         'wiki/job/Makefile', 'wiki/personal/jurnal.json',
                                         'references/data/raw-manifest.jsonl', 'references/vault-exclude.txt'})
        self.assertEqual((fisiere['wiki/job/Makefile']['ext'], fisiere['wiki/job/Makefile']['name']), ('', 'Makefile'), 'fara extensie')
        self.assertEqual(fisiere['wiki/job/note.txt']['ext'], 'txt')
        self.assertEqual(fisiere['wiki/job/note.txt']['size'], len(NOTE['wiki/job/note.txt']))
        self.assertEqual(set(fisiere['wiki/job/poza.png']), {'path', 'name', 'ext', 'size', 'mtime'})
        self.assertEqual((fisiere['wiki/job/raport.docx']['name'], fisiere['wiki/job/raport.docx']['ext'],
                          fisiere['wiki/job/raport.docx']['size']), ('raport.docx', 'docx', len(DOCX)))
        self.assertGreater(fisiere['wiki/job/poza.png']['mtime'], 0)
        self.assertNotIn('wiki/job/.ascuns.txt', fisiere, 'componenta ascunsa: ruta de fisier o refuza oricum')
        self.assertNotIn('wiki/job/scapa.pdf', fisiere, 'legatura simbolica neurmarita nu apare')
        # `notes` ramane ce era: doar .md
        self.assertTrue(all(n['path'].endswith('.md') for n in j['notes']))
        self.assertEqual(set(j), {'commit', 'count', 'notes', 'file_count', 'files'})

    def test_files_pentru_dispozitiv_fara_ce_e_exclus(self):
        cai = {f['path'] for f in self.get('/api/vault/tree').get_json()['files']}
        self.assertEqual(cai, {'wiki/job/poza.png', 'wiki/job/desen.svg', 'wiki/job/raport.docx', 'wiki/job/note.txt',
                               'wiki/job/pagina.html', 'wiki/job/program.exe', 'wiki/job/arhiva.zip', 'wiki/job/Makefile',
                               'references/data/raw-manifest.jsonl'})
        self.assertNotIn('wiki/personal/jurnal.json', cai, 'un tip nou, in folderul exclus')
        self.assertNotIn('references/vault-exclude.txt', cai, 'lista de excluderi: minimul din cod')

    def test_etag_tine_cont_si_de_files(self):
        r = self.get('/api/vault/tree', token=FULL)
        etag = r.headers['ETag']
        commit, note, fisiere = vault._arbore(self.vault)
        extra = {'path': 'wiki/job/nou.png', 'name': 'nou.png', 'ext': 'png', 'size': 8, 'mtime': 1.0}
        # acelasi commit, alta lista de fisiere: amprenta trebuie sa se schimbe (altfel clientul ar primi 304 si ar pastra lista veche)
        with mock.patch.object(vault, '_arbore', return_value=(commit, note, fisiere + [extra])):
            r2 = self.get('/api/vault/tree', token=FULL, headers={'If-None-Match': etag})
        self.assertEqual(r2.status_code, 200)
        self.assertNotEqual(r2.headers['ETag'], etag)
        self.assertIn('wiki/job/nou.png', {f['path'] for f in r2.get_json()['files']})
        self.assertEqual(self.get('/api/vault/tree', token=FULL, headers={'If-None-Match': etag}).status_code, 304)

    def test_doar_md_urmarite_de_git(self):
        scrie(self.vault, 'wiki/job/neurmarita.md', '# N\n')                       # pe disc, dar nu in git
        cai = {n['path'] for n in self.get('/api/vault/tree', token=FULL).get_json()['notes']}
        self.assertNotIn('wiki/job/neurmarita.md', cai)
        self.assertNotIn('wiki/job/poza.png', cai)
        self.assertNotIn('wiki/job/note.txt', cai, 'un .txt e in `files`, nu in `notes`')
        scrie(self.vault, 'wiki/job/neurmarit.txt', 'x')
        self.assertNotIn('wiki/job/neurmarit.txt', {f['path'] for f in self.get('/api/vault/tree', token=FULL).get_json()['files']})

    def test_cache_pe_commit_si_reimprospatare(self):
        r1 = self.get('/api/vault/tree', token=FULL).get_json()
        with mock.patch.object(vault, '_titlu', wraps=vault._titlu) as titlu:
            r2 = self.get('/api/vault/tree', token=FULL).get_json()
            self.assertEqual(titlu.call_count, 0, 'acelasi commit: din cache')
        self.assertEqual(r1, r2)
        scrie(self.vault, 'wiki/job/noua.md', '# Noua\n')
        git(self.vault, 'add', '--', 'wiki/job/noua.md')
        git(self.vault, 'commit', '-q', '-m', 'noua')
        with mock.patch.object(vault, '_titlu', wraps=vault._titlu) as titlu:
            r3 = self.get('/api/vault/tree', token=FULL).get_json()
            self.assertEqual(titlu.call_count, 1, 'doar fisierul nou isi citeste titlul')
        self.assertNotEqual(r3['commit'], r1['commit'])
        self.assertIn('wiki/job/noua.md', {n['path'] for n in r3['notes']})
        self.assertGreaterEqual(self.refresh.call_count, 3, 'fiecare cerere cheama _maybe_refresh_vault')

    def test_etag_si_304(self):
        r = self.get('/api/vault/tree', token=FULL)
        etag = r.headers['ETag']
        r2 = self.get('/api/vault/tree', token=FULL, headers={'If-None-Match': etag})
        self.assertEqual(r2.status_code, 304)
        self.assertNotEqual(self.get('/api/vault/tree').headers['ETag'], etag, 'dispozitivul are alta lista, alt ETag')

    def test_oglinda_fara_git_da_503(self):
        d = self.dir_temp()
        from utils import set_app_setting
        set_app_setting('obsidian_vault_path', d)
        r = self.get('/api/vault/tree', token=FULL)
        self.assertEqual((r.status_code, r.get_json()['code']), (503, 'vault_fara_git'))

    def test_fara_autentificare_401(self):
        self.assertEqual(self.get('/api/vault/tree', token=None).status_code, 401)
        self.assertEqual(self.get('/api/vault/tree', token='gresit').status_code, 401)


class Raw(CuOglinda):

    def raw(self, token=FULL, **q):
        return self.get('/api/vault/raw', token=token, query_string=q)

    def test_radacina_are_foldere_cu_numar_si_fisiere_directe(self):
        j = self.raw().get_json()
        self.assertEqual(j['dir'], '')
        self.assertEqual(j['folders'], [{'name': 'clienti', 'count': 3}, {'name': 'fam', 'count': 3},
                                        {'name': 'mail-attachments', 'count': 1}, {'name': 'sub', 'count': 2}])
        self.assertEqual([f['path'] for f in j['files']], ['raw/desen.dwg', 'raw/legatura.pdf', 'raw/manual.pdf'])
        self.assertEqual(j['count'], 12, 'tot ce e pe disc si vizibil: 3 + 3 + 1 + 2 + 3')
        man = j['files'][2]
        self.assertEqual(man, {'path': 'raw/manual.pdf', 'name': 'manual.pdf', 'ext': 'pdf', 'size': len(PDF), 'pages': 14,
                               'doc': '3AUA0000231852', 'rev': 'F'})

    def test_lista_vine_de_pe_disc_nu_din_manifest(self):
        cai = {}

        def aduna(dir_=''):
            j = self.raw(dir=dir_).get_json()
            cai.update((f['path'], f) for f in j['files'])
            for fo in j['folders']:
                aduna((dir_ + '/' if dir_ else '') + fo['name'])
        aduna()
        self.assertEqual(len(cai), 12)
        for lipsa in ('raw/.ascuns/x.pdf', 'raw/lipsa.pdf'):
            self.assertNotIn(lipsa, cai, 'ascuns sau doar in manifest')
        # o extensie pe care manifestul de azi o ignora, cu rand in manifest dar fara pagini
        self.assertEqual(cai['raw/desen.dwg'], {'path': 'raw/desen.dwg', 'name': 'desen.dwg', 'ext': 'dwg', 'size': 6,
                                                 'pages': None, 'doc': None, 'rev': None})
        # un fisier de pe disc fara rand in manifest: metadate null, marimea de pe disc
        self.assertEqual(cai['raw/mail-attachments/nou.xlsx'], {'path': 'raw/mail-attachments/nou.xlsx', 'name': 'nou.xlsx', 'ext': 'xlsx',
                                                                  'size': 6, 'pages': None, 'doc': None, 'rev': None})
        self.assertEqual(cai['raw/clienti/notite.txt']['ext'], 'txt')
        self.assertEqual(cai['raw/manual.pdf']['size'], len(PDF), 'marimea e a discului')

    def test_marimea_din_manifest_nu_conteaza(self):
        scrie(self.vault, 'references/data/raw-manifest.jsonl',
              json.dumps(rand_manifest('manual.pdf', size=999999, pages=14)) + '\n')
        f = self.raw().get_json()['files'][2]
        self.assertEqual((f['name'], f['size'], f['pages']), ('manual.pdf', len(PDF), 14))

    def test_un_subfolder(self):
        j = self.raw(dir='fam').get_json()
        self.assertEqual((j['dir'], j['count']), ('fam', 3))
        self.assertEqual([(f['name'], f['pages']) for f in j['files']], [('a.pdf', 10), ('b.pdf', 20)])
        self.assertEqual(j['folders'], [{'name': 'sub', 'count': 1}])
        self.assertEqual(self.raw(dir='raw/fam/').get_json(), j, 'prefixul raw/ si slash-ul final se accepta')
        self.assertEqual(self.raw(dir='fam/sub').get_json()['files'][0]['pages'], 5)

    def test_dispozitivul_nu_vede_excluderile_nici_pe_cale_reala(self):
        j = self.raw(token=DEVICE).get_json()
        self.assertEqual([f['name'] for f in j['folders']], ['fam', 'mail-attachments', 'sub'])
        self.assertEqual([f['path'] for f in j['files']], ['raw/desen.dwg', 'raw/manual.pdf'], 'legatura.pdf duce in raw/clienti/: exclusa')
        self.assertEqual(j['count'], 8)
        self.assertEqual(self.raw(token=DEVICE, dir='clienti').status_code, 403)
        self.assertEqual(self.raw(token=DEVICE, dir='clienti/nu-exista').status_code, 403, '403 inainte de 404')
        self.assertEqual(self.raw(dir='clienti').status_code, 200)
        cai = {f['path'] for f in self.raw(token=FULL, dir='clienti').get_json()['files']}
        self.assertIn('raw/clienti/notite.txt', cai, 'sesiunea vede si un tip nou')

    def test_cai_gresite(self):
        self.assertEqual(self.raw(dir='nu-exista').status_code, 404)
        self.assertEqual(self.raw(dir='fam/nu-exista').status_code, 404)
        self.assertEqual(self.raw(dir='.ascuns').status_code, 403)
        self.assertEqual(self.raw(dir='fam/../clienti').status_code, 403)
        self.assertEqual(self.raw(dir='fam\x00').status_code, 400)
        self.assertEqual(self.get('/api/vault/raw', token=None).status_code, 401)

    def test_etag_si_304(self):
        r = self.raw()
        etag = r.headers['ETag']
        self.assertEqual(self.get('/api/vault/raw', headers={'If-None-Match': etag}, token=FULL).status_code, 304)
        self.assertNotEqual(self.raw(token=DEVICE).headers['ETag'], etag)
        self.assertNotEqual(self.raw(dir='fam').headers['ETag'], etag)

    def test_cache_pe_mtime_si_marime_si_reverificarea_discului(self):
        self.raw()
        meta = vault._manifest_cache['meta']
        with mock.patch.object(vault, '_parcurge_raw', wraps=vault._parcurge_raw) as parcurge:
            self.raw()
            self.assertIs(vault._manifest_cache['meta'], meta, 'manifest neschimbat: din cache')
            self.assertEqual(parcurge.call_count, 0, 'discul nu se parcurge a doua oara in acelasi minut')
            os.remove(os.path.join(self.insync, 'fam', 'b.pdf'))
            scrie(self.insync, 'fam/d.pdf', PDF)
            self.assertEqual(self.raw(dir='fam').get_json()['count'], 3, 'discul se reverifica doar dupa un minut')
            vault._manifest_cache['verificat'] -= vault.VERIFICARE_DISC_S + 1
            j = self.raw(dir='fam').get_json()
            self.assertEqual(parcurge.call_count, 1)
            self.assertEqual([f['name'] for f in j['files']], ['a.pdf', 'd.pdf'])
            self.assertEqual([f['pages'] for f in j['files']], [10, None])
        # manifest schimbat: metadatele se refac pe loc, fara o noua parcurgere a discului
        with mock.patch.object(vault, '_parcurge_raw', wraps=vault._parcurge_raw) as parcurge:
            scrie(self.vault, 'references/data/raw-manifest.jsonl', MANIFEST + json.dumps(rand_manifest('fam/d.pdf', pages=7)) + '\n')
            j = self.raw(dir='fam').get_json()
            self.assertEqual([f['pages'] for f in j['files']], [10, 7])
            self.assertEqual(parcurge.call_count, 0)
        self.assertIsNot(vault._manifest_cache['meta'], meta)

    def test_manifest_lipsa_nu_strica_lista(self):
        os.remove(os.path.join(self.vault, 'references', 'data', 'raw-manifest.jsonl'))
        r = self.raw()
        self.assertEqual(r.status_code, 200)
        j = r.get_json()
        self.assertEqual(j['count'], 12)
        manual = j['files'][2]
        self.assertEqual((manual['path'], manual['size'], manual['pages'], manual['doc'], manual['rev']),
                         ('raw/manual.pdf', len(PDF), None, None, None))
        self.assertEqual(self.raw(token=DEVICE).get_json()['count'], 8)

    def test_manifest_disparut_o_clipa_si_revenit(self):
        # `git reset --hard` in fundal poate scoate fisierul pentru cateva milisecunde: fisierele raman, metadatele se intorc cu manifestul
        cale = os.path.join(self.vault, 'references', 'data', 'raw-manifest.jsonl')
        bun = self.raw(dir='fam').get_json()
        copie = cale + '.bak'
        os.rename(cale, copie)
        j = self.raw(dir='fam').get_json()
        self.assertEqual((j['count'], [(f['name'], f['pages']) for f in j['files']]), (3, [('a.pdf', None), ('b.pdf', None)]))
        os.rename(copie, cale)
        self.assertEqual(self.raw(dir='fam').get_json(), bun)

    def test_manifest_ilizibil_nu_strica_lista_si_se_reciteste(self):
        bun = self.raw(dir='fam').get_json()
        scrie(self.vault, 'references/data/raw-manifest.jsonl', MANIFEST + '\n')      # alta marime: se vrea recitit
        with mock.patch.object(vault, '_citeste_manifest', side_effect=OSError('busy')):
            r = self.raw(dir='fam')
            self.assertEqual(r.status_code, 200)
            self.assertEqual([(f['name'], f['pages']) for f in r.get_json()['files']], [('a.pdf', None), ('b.pdf', None)])
        self.assertEqual(self.raw(dir='fam').get_json(), bun, 'la urmatoarea cerere manifestul se citeste din nou')

    def test_etag_se_schimba_cand_se_schimba_discul(self):
        etag = self.raw(dir='fam').headers['ETag']
        conditional = lambda: self.get('/api/vault/raw', token=FULL, headers={'If-None-Match': etag}, query_string={'dir': 'fam'})
        scrie(self.insync, 'fam/e.txt', 'x')
        self.assertEqual(conditional().status_code, 304, 'inainte de reverificarea discului lista e cea veche')
        vault._manifest_cache['verificat'] -= vault.VERIFICARE_DISC_S + 1
        r = conditional()
        self.assertEqual(r.status_code, 200)
        self.assertNotEqual(r.headers['ETag'], etag)
        self.assertIn('raw/fam/e.txt', {f['path'] for f in r.get_json()['files']})
        etag = r.headers['ETag']
        scrie(self.insync, 'fam/e.txt', 'xxxxx')                                  # aceeasi cale, alta marime
        vault._manifest_cache['verificat'] -= vault.VERIFICARE_DISC_S + 1
        self.assertEqual(conditional().status_code, 200)

    def test_legaturi_si_nume_pe_care_ruta_de_fisier_le_refuza_nu_apar(self):
        afara = os.path.join(self.radacina, 'afara', 'scapa.pdf')
        try:
            os.symlink(afara, os.path.join(self.insync, 'scapa-leg.pdf'))                             # iese din oglinda si din raw
            os.symlink(os.path.join(self.vault, 'wiki', 'job', 'a.md'), os.path.join(self.insync, 'spre-nota.md'))   # ramane in oglinda
            os.symlink(os.path.join(self.insync, 'fam'), os.path.join(self.insync, 'folder-leg'))     # folder-legatura: nu se urmareste
            os.symlink(os.path.join(self.insync, 'nu-exista.pdf'), os.path.join(self.insync, 'rupta.pdf'))
            os.symlink(os.path.join(self.vault, '.claude', 'regula.md'), os.path.join(self.insync, 'spre-ascuns.md'))
        except (OSError, NotImplementedError):
            self.skipTest('legaturile simbolice cer drepturi pe masina asta')
        scrie(self.insync, 'cu\ttab.txt', 'x')
        try:
            scrie(self.insync, 'a\udcffb.txt', 'x')                                         # nume care nu e UTF-8 valid
        except (OSError, UnicodeError):
            pass                                                                           # sistem de fisiere care nu primeste numele
        vault._manifest_cache['verificat'] -= vault.VERIFICARE_DISC_S + 1
        cai = {f['path'] for f in self.raw().get_json()['files']}
        self.assertIn('raw/spre-nota.md', cai)
        for lipsa in ('raw/scapa-leg.pdf', 'raw/rupta.pdf', 'raw/spre-ascuns.md', 'raw/folder-leg', 'raw/cu\ttab.txt'):
            self.assertNotIn(lipsa, cai, lipsa)
        self.assertEqual(self.raw(dir='folder-leg').status_code, 404, 'continutul unui folder-legatura nu se listeaza')
        self.assertTrue(all('\udcff' not in c for c in cai))
        self.assertEqual(self.get('/vault-file/raw/scapa-leg.pdf', token=FULL).status_code, 403, 'aceeasi regula ca la ruta de fisier')
        self.assertEqual(self.get('/vault-file/raw/spre-nota.md', token=FULL).status_code, 200)

    def test_aceeasi_cale_scrisa_diferit_in_manifest_da_o_singura_linie_de_metadate(self):
        scrie(self.vault, 'references/data/raw-manifest.jsonl',
              MANIFEST + json.dumps(rand_manifest('fam//a.pdf', pages=99)) + '\n' + json.dumps(rand_manifest('fam\\b.pdf', pages=77)) + '\n')
        j = self.raw(dir='fam').get_json()
        self.assertEqual(j['count'], 3)
        self.assertEqual([(f['path'], f['pages']) for f in j['files']], [('raw/fam/a.pdf', 10), ('raw/fam/b.pdf', 20)], 'primul rand ramane')
        self.assertEqual(self.raw().get_json()['count'], 12)

    def test_lista_filtrata_pentru_dispozitiv_se_tine_in_cache(self):
        with mock.patch.object(vault, '_exclus_real', wraps=vault._exclus_real) as real:
            prima = self.raw(token=DEVICE).get_json()
            apeluri = real.call_count
            self.assertGreater(apeluri, 5)
            self.assertEqual(self.raw(token=DEVICE).get_json(), prima)
            self.assertEqual(real.call_count, apeluri, 'a doua cerere nu mai ruleaza realpath pe fiecare rand')
            self.assertEqual(self.raw(token=DEVICE, dir='fam').status_code, 200)
            self.assertEqual(real.call_count, apeluri + 1, 'dir= nu e in cheie: doar verificarea folderului cerut')
            vault._manifest_cache['verificat'] -= vault.VERIFICARE_DISC_S + 1
            self.raw(token=DEVICE)
            self.assertGreater(real.call_count, apeluri, 'dupa reverificarea existentei se filtreaza din nou')
        # alte reguli de excludere -> alta cheie, deci alt rezultat (nu cel din cache)
        scrie(self.vault, 'references/vault-exclude.txt', 'raw/clienti/\nraw/fam/\n')
        j = self.raw(token=DEVICE).get_json()
        self.assertEqual([f['name'] for f in j['folders']], ['mail-attachments', 'sub'])

    def test_trei_mii_de_intrari_pentru_dispozitiv(self):
        linii = [MANIFEST]
        for i in range(30):
            for j in range(100):
                cale = 'mare/f%02d/m%03d.pdf' % (i, j)
                scrie(self.insync, cale, b'%PDF-1.4')
                linii.append(json.dumps(rand_manifest(cale, pages=j)) + '\n')
        scrie(self.vault, 'references/data/raw-manifest.jsonl', ''.join(linii))
        t0 = time.time()
        j = self.raw(token=DEVICE).get_json()
        durata = time.time() - t0
        self.assertEqual(dict((f['name'], f['count']) for f in j['folders'])['mare'], 3000)
        self.assertLess(durata, 5, 'durata: %.2f s' % durata)


class Nota(CuOglinda):

    def test_nota_cu_mtime_si_refresh(self):
        r = self.get('/api/vault/note', query_string={'path': 'wiki/job/a.md'})
        self.assertEqual(r.status_code, 200)
        corp = r.get_json()
        self.assertEqual((corp['path'], corp['title'], corp['content']), ('wiki/job/a.md', 'a', NOTE['wiki/job/a.md']))
        self.assertGreater(corp['mtime'], 0)
        self.assertEqual(self.refresh.call_count, 1)

    def test_cerere_gresita(self):
        self.assertEqual(self.get('/api/vault/note').status_code, 400)
        self.assertEqual(self.get('/api/vault/note', query_string={'path': 'wiki/job/note.txt'}).status_code, 404, 'nu e .md')

    def test_caractere_de_control_in_cale_dau_400_nu_500(self):
        ruta = '/api/vault/note'
        for token in (DEVICE, FULL):
            for rau in ('wiki/job/a.md\x00.png', 'wiki/job/a.md\x00', 'wiki/job/\x01a.md', 'wiki/job/a.md\n'):
                with self.subTest(ruta=ruta, rau=rau, token=token):
                    r = self.get(ruta, token=token, query_string={'path': rau})
                    self.assertEqual((r.status_code, r.get_json()['code']), (400, 'cale_invalida'))
        self.assertEqual(self.get('/api/vault/note', query_string={'path': 'wiki/job/a.md'}).status_code, 200)

    def test_vault_neconfigurat(self):
        from utils import set_app_setting
        set_app_setting('obsidian_vault_path', os.path.join(self.vault, 'nu-exista'))
        for ruta in ('/api/vault/tree', '/api/vault/note?path=a.md', '/api/vault/search?q=x', '/api/vault/link?path=a.pdf'):
            r = self.get(ruta, token=FULL)
            self.assertEqual((r.status_code, r.get_json()['code']), (400, 'vault_neconfigurat'), ruta)


class CautareSiTermen(CuOglinda):

    IESIRE = (' [job] Defect la pamant › Earth fault\n    wiki/job/a.md:3\n    ## >>Earth fault<< F30001\n\n'
              ' [notes] Nota\n    ../scapa.md:1\n    x\n')

    def test_argumentele_subprocesului_si_forma_raspunsului(self):
        with mock.patch.object(vault, '_ruleaza_script', return_value=(0, self.IESIRE, '')) as ruleaza:
            r = self.get('/api/vault/search', query_string={'q': '--build', 'kind': 'job', 'n': '3'})
        self.assertEqual(r.status_code, 200)
        vault_arg, argv = ruleaza.call_args.args
        self.assertEqual(vault_arg, self.vault)
        self.assertEqual(argv, ['tools/vaultq.py', '-n', '9', '--kind', 'job', '--', '--build'])
        self.assertEqual(r.get_json()['results'], [{'path': 'wiki/job/a.md', 'line': 3, 'title': 'Defect la pamant › Earth fault',
                                                    'snippet': '## Earth fault F30001', 'zone': 'job'}],
                         'o cale cu `..` din iesire se scoate')

    def test_validarea_parametrilor(self):
        with mock.patch.object(vault, '_ruleaza_script', return_value=(0, '', '')) as ruleaza:
            for params in ({}, {'q': ''}, {'q': 'x' * 201}, {'q': 'a\x00b'}, {'q': 'x', 'kind': 'tools'}, {'q': 'x', 'n': 'abc'}):
                with self.subTest(params=params):
                    self.assertEqual(self.get('/api/vault/search', query_string=params).status_code, 400)
            self.assertEqual(ruleaza.call_count, 0)
            self.get('/api/vault/search', query_string={'q': 'x', 'n': '999'})
            self.assertEqual(ruleaza.call_args.args[1][2], '75', 'n se plafoneaza la 25 (x3)')

    def test_timeout_si_esec(self):
        with mock.patch.object(vault, '_ruleaza_script', side_effect=vault.Refuz(504, 'timeout', 'depasit')):
            r = self.get('/api/vault/search', query_string={'q': 'x'})
            self.assertEqual((r.status_code, r.get_json()['code']), (504, 'timeout'))
        with mock.patch.object(vault, '_ruleaza_script', return_value=(3, '', 'boom')):
            self.assertEqual(self.get('/api/vault/search', query_string={'q': 'x'}).status_code, 502)

    def test_subprocesul_real_are_mediul_curat_si_timeout(self):
        os.environ['PIF_API_TOKEN'], os.environ['PIF_DEVICE_TOKEN'] = FULL, DEVICE
        with mock.patch.object(vault.subprocess, 'run') as run:
            run.return_value = mock.Mock(returncode=0, stdout='', stderr='')
            vault._ruleaza_script(self.vault, ['tools/vaultq.py', 'x'])
            kw = run.call_args.kwargs
            self.assertEqual(run.call_args.args[0][1:], ['-s', 'tools/vaultq.py', 'x'])
            self.assertEqual((kw['cwd'], kw['timeout']), (self.vault, vault.TIMEOUT_SCRIPT))
            for secret in ('PIF_API_TOKEN', 'PIF_DEVICE_TOKEN', 'PIF_DASHBOARD_PIN', 'SECRET_KEY'):
                self.assertNotIn(secret, kw['env'])
            run.side_effect = subprocess.TimeoutExpired('x', 25)
            with self.assertRaises(vault.Refuz) as ctx:
                vault._ruleaza_script(self.vault, ['tools/vaultq.py', 'x'])
            self.assertEqual(ctx.exception.status, 504)

    def test_termen_cere_familie_si_o_valideaza(self):
        for params, cod in (({'q': 'x'}, 'lipseste_family'), ({'q': 'x', 'family': 'Abb Acs'}, 'family_invalid'),
                            ({'q': 'x', 'family': '-a'}, 'family_invalid'), ({'family': 'abb-acs880'}, 'lipseste_q')):
            with self.subTest(params=params):
                r = self.get('/api/vault/term', query_string=params)
                self.assertEqual((r.status_code, r.get_json()['code']), (400, cod))

    def test_termen_argumente_si_forma(self):
        import json
        date = {'claims': [{'path': 'abb/man.pdf', 'page': 7, 'doc': 'D', 'rev': 'C', 'key': '30.12', 'tier': 'verified',
                            'usable': True, 'fw': '3.4', 'fields': {'name': 'Nume', 'description': 'Desc'}}],
                'nodes': [{'path': 'abb/man.pdf', 'page': 5, 'page_end': 9, 'title': 'T', 'trail': ['A', 'B'], 'summary': 'S'}],
                'pages': [{'path': 'abb\\man.pdf', 'page': 11, 'snippet': 'f', 'ocr': False},
                          {'path': 'abb/nu-pdf.txt', 'page': 1, 'snippet': 'x'}, {'path': '../x.pdf', 'page': 1}]}
        with mock.patch.object(vault, '_ruleaza_script', return_value=(0, json.dumps(date), '')) as ruleaza:
            r = self.get('/api/vault/term', query_string={'q': '-v', 'family': 'abb-acs880', 'n': '4'})
        self.assertEqual(ruleaza.call_args.args[1], ['tools/kb.py', 'find', '--family', 'abb-acs880', '--limit', '4',
                                                      '--json', '-q', '--', '-v'])
        rez = r.get_json()['results']
        self.assertEqual([(x['kind'], x['pdf'], x['page']) for x in rez],
                         [('claim', 'raw/abb/man.pdf', 7), ('node', 'raw/abb/man.pdf', 5), ('page', 'raw/abb/man.pdf', 11)])
        self.assertEqual((rez[0]['verified'], rez[1]['verified'], rez[2]['verified']), (True, False, False))
        self.assertEqual(rez[1]['trail'], 'A › B')
        self.assertIn('30.12', rez[0]['snippet'])

    def test_termen_familie_necunoscuta_si_json_stricat(self):
        with mock.patch.object(vault, '_ruleaza_script', return_value=(2, '', 'nu exista')):
            r = self.get('/api/vault/term', query_string={'q': 'x', 'family': 'nu-exista'})
            self.assertEqual((r.status_code, r.get_json()['code']), (400, 'familie_necunoscuta'))
        with mock.patch.object(vault, '_ruleaza_script', return_value=(0, 'nu e json', '')):
            self.assertEqual(self.get('/api/vault/term', query_string={'q': 'x', 'family': 'abb-acs880'}).status_code, 502)
        with mock.patch.object(vault, '_ruleaza_script', return_value=(1, '', '')):
            r = self.get('/api/vault/term', query_string={'q': 'x', 'family': 'abb-acs880'})
            self.assertEqual((r.status_code, r.get_json()['count']), (200, 0))


class LinkSiFisier(CuOglinda):

    def url(self, path, token=FULL, **extra):
        r = self.link(path, token=token, **extra)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def test_linkul_are_forma_ceruta_si_se_deschide_fara_alta_credentiala(self):
        j = self.url('raw/manual.pdf')
        self.assertRegex(j['url'], r'^/vault-file/raw/manual\.pdf\?e=\d+&s=[0-9a-f]{64}$')
        self.assertEqual((j['url'], j['converted'], j['name'], j['ext']), (j['original_url'], False, 'manual.pdf', 'pdf'))
        self.assertAlmostEqual(j['expires'], time.time() + 7200, delta=30)
        r = self.get(j['url'], token=None)
        self.assertEqual((r.status_code, r.data), (200, PDF))
        self.assertEqual(r.headers['Content-Type'], 'application/pdf')
        self.assertEqual(r.headers['Cache-Control'], 'private, max-age=3600')
        self.assertEqual(r.headers['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(r.headers['Accept-Ranges'], 'bytes')
        self.assertNotIn('Content-Encoding', r.headers)
        self.assertNotIn('Set-Cookie', r.headers)
        self.assertNotIn('Vary', r.headers)

    def test_range_da_206_cu_lungimea_corecta(self):
        j = self.url('raw/manual.pdf')
        r = self.get(j['url'], token=None, headers={'Range': 'bytes=100-299'})
        self.assertEqual(r.status_code, 206)
        self.assertEqual(r.data, PDF[100:300])
        self.assertEqual(r.headers['Content-Length'], '200')
        self.assertEqual(r.headers['Content-Range'], 'bytes 100-299/%d' % len(PDF))
        r = self.get(j['url'], token=None, headers={'Range': 'bytes=-50'})
        self.assertEqual((r.status_code, r.data), (206, PDF[-50:]))
        r = self.get(j['url'], token=None, headers={'Range': 'bytes=%d-' % (len(PDF) + 5)})
        self.assertEqual(r.status_code, 416)

    def test_range_pe_un_pdf_mare_temporar(self):
        mare = b'%PDF-1.4\n' + os.urandom(3 * 1024 * 1024)
        scrie(self.insync, 'mare.pdf', mare)
        j = self.url('raw/mare.pdf')
        r = self.get(j['url'], token=None, headers={'Range': 'bytes=1000000-1999999'})
        self.assertEqual((r.status_code, len(r.data), r.headers['Content-Length']), (206, 1000000, '1000000'))
        self.assertEqual(r.data, mare[1000000:2000000])

    def test_fisier_din_oglinda_nu_doar_din_raw(self):
        r = self.get(self.url('wiki/job/poza.png')['url'], token=None)
        self.assertEqual((r.status_code, r.headers['Content-Type']), (200, 'image/png'))
        self.assertEqual(r.headers['Content-Disposition'], "inline; filename*=UTF-8''poza.png")

    def test_svg_cu_sandbox(self):
        r = self.get(self.url('wiki/job/desen.svg')['url'], token=None)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.headers['Content-Type'].startswith('image/svg+xml'))
        self.assertEqual(r.headers['Content-Security-Policy'], 'sandbox')

    def test_un_text_se_serveste_ca_text_inline_cu_sandbox(self):
        j = self.url('wiki/job/note.txt')
        self.assertEqual((j['url'], j['converted'], j['conversion_available'], j['ext'], j['name']),
                         (j['original_url'], False, False, 'txt', 'note.txt'))
        r = self.get(j['url'], token=None)
        self.assertEqual((r.status_code, r.data), (200, NOTE['wiki/job/note.txt'].encode()))
        self.assertEqual(r.headers['Content-Type'], 'text/plain; charset=utf-8')
        self.assertEqual(r.headers['Content-Disposition'], "inline; filename*=UTF-8''note.txt")
        self.assertEqual(r.headers['Content-Security-Policy'], 'sandbox')
        self.assertEqual(r.headers['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(self.get(j['url'], token=None, headers={'Range': 'bytes=0-3'}).status_code, 206)
        for rel in ('wiki/job/a.md', 'references/data/raw-manifest.jsonl', 'raw/clienti/notite.txt'):
            with self.subTest(rel=rel):
                r = self.get(self.url(rel)['url'], token=None)
                self.assertEqual((r.status_code, r.headers['Content-Type']), (200, 'text/plain; charset=utf-8'))
                self.assertEqual(r.headers['Content-Security-Policy'], 'sandbox')

    def test_html_nu_se_randeaza_pe_originea_serverului(self):
        j = self.url('wiki/job/pagina.html')
        r = self.get(j['url'], token=None)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers['Content-Type'], 'text/plain; charset=utf-8')
        self.assertNotIn('html', r.headers['Content-Type'])
        self.assertTrue(r.headers['Content-Disposition'].startswith('inline'))
        self.assertEqual((r.headers['Content-Security-Policy'], r.headers['X-Content-Type-Options']), ('sandbox', 'nosniff'))
        self.assertEqual(r.data, NOTE['wiki/job/pagina.html'].encode())

    def test_extensiile_din_lista_de_text_si_tipul_celorlalte(self):
        for ext in vault.EXT_TEXT:
            self.assertEqual(vault._tip_fisier(ext), 'text/plain; charset=utf-8', ext)
        for ext in ('exe', 'zip', 'dwg', 'gz', 'msg', 'heic', 'dump', 'dcparamsbak', 'gdc', ''):
            self.assertEqual(vault._tip_fisier(ext), 'application/octet-stream', ext)
        for ext, tip in vault.EXT_PERMISE.items():
            self.assertEqual(vault._tip_fisier(ext), tip, 'tipurile de azi nu se schimba')
        self.assertTrue({'txt', 'json', 'py', 'ps1', 'sh', 'xml', 'yml', 'html', 'md', 'bas'} <= set(vault.EXT_TEXT))
        self.assertFalse(set(vault.EXT_TEXT) & set(vault.EXT_PERMISE), 'csv si svg raman cu tipul si regulile lor')

    def test_binarele_se_descarca_si_nu_se_randeaza(self):
        for rel, nume, ext in (('wiki/job/program.exe', 'program.exe', 'exe'), ('wiki/job/arhiva.zip', 'arhiva.zip', 'zip'),
                               ('raw/desen.dwg', 'desen.dwg', 'dwg'), ('wiki/job/Makefile', 'Makefile', '')):
            with self.subTest(rel=rel):
                j = self.url(rel)
                self.assertEqual((j['ext'], j['name'], j['converted'], j['conversion_available'], j['url']),
                                 (ext, nume, False, False, j['original_url']))
                r = self.get(j['url'], token=None)
                self.assertEqual(r.status_code, 200)
                self.assertEqual(r.headers['Content-Type'], 'application/octet-stream')
                self.assertEqual(r.headers['Content-Disposition'], "attachment; filename*=UTF-8''%s" % nume)
                self.assertEqual(r.headers['Content-Security-Policy'], 'sandbox')
                self.assertEqual(r.headers['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(self.get('/vault-file/wiki/job/program.exe', token=FULL, query_string={'f': 'pdf'}).status_code, 400,
                         'doar Office se converteste')

    def test_tipurile_vechi_isi_pastreaza_antetele(self):
        # fara `sandbox`: aplicatia pune propria politica implicita pe orice raspuns, iar pdf.js si <img> merg cu ea
        for rel, tip, dispozitie, sandbox in (('raw/manual.pdf', 'application/pdf', 'inline', False),
                                              ('wiki/job/poza.png', 'image/png', 'inline', False),
                                              ('wiki/job/desen.svg', 'image/svg+xml', 'inline', True),
                                              ('wiki/job/raport.docx', EXT_DOCX, 'attachment', False)):
            with self.subTest(rel=rel):
                r = self.get(self.url(rel)['original_url'], token=None)
                self.assertEqual(r.status_code, 200)
                self.assertTrue(r.headers['Content-Type'].startswith(tip))
                self.assertTrue(r.headers['Content-Disposition'].startswith(dispozitie))
                self.assertEqual(r.headers.get('Content-Security-Policy') == 'sandbox', sandbox)
                self.assertEqual(r.headers['X-Content-Type-Options'], 'nosniff')

    def test_dispozitivul_nu_citeste_un_fisier_exclus_de_un_tip_nou(self):
        for rel in ('wiki/personal/jurnal.json', 'raw/clienti/notite.txt', 'tools/script.py', 'references/vault-exclude.txt'):
            with self.subTest(rel=rel):
                self.assertEqual(self.link(rel).status_code, 403)
                self.assertEqual(self.get('/vault-file/' + rel).status_code, 403)
                self.assertEqual(self.link(rel, token=FULL).status_code, 200)
        exp = int(time.time()) + 600
        with self.app_module.app.app_context():
            s_d = vault._semneaza('d', 'vault', '', exp, 'wiki/personal/jurnal.json')
            s_f = vault._semneaza('f', 'vault', '', exp, 'wiki/personal/jurnal.json')
        self.assertEqual(self.get('/vault-file/wiki/personal/jurnal.json', token=None, query_string={'e': exp, 's': s_d}).status_code, 403)
        r = self.get('/vault-file/wiki/personal/jurnal.json', token=None, query_string={'e': exp, 's': s_f})
        self.assertEqual((r.status_code, r.data), (200, NOTE['wiki/personal/jurnal.json'].encode()))
        self.assertNotIn(b'secret', self.get('/vault-file/wiki/personal/jurnal.json').data)

    def test_semnatura_expirata(self):
        j = self.url('raw/manual.pdf')
        real = time.time
        with mock.patch.object(vault.time, 'time', lambda: real() + 7300):
            r = self.get(j['url'], token=None)
        self.assertEqual((r.status_code, r.get_json()['code']), (403, 'link_expirat'))
        with mock.patch.object(vault.time, 'time', lambda: real() + 7000):
            self.assertEqual(self.get(j['url'], token=None).status_code, 200)

    def test_semnatura_alterata_sau_pentru_alta_cale_sursa_varianta(self):
        j = self.url('raw/manual.pdf')
        baza, _, interogare = j['url'].partition('?')
        parametri = dict(p.split('=') for p in interogare.split('&'))
        variante = {
            's alterat': (baza, {**parametri, 's': parametri['s'][:-1] + ('0' if parametri['s'][-1] != '0' else '1')}),
            's scurt': (baza, {**parametri, 's': parametri['s'][:10]}),
            's lipsa': (baza, {'e': parametri['e']}),
            'e schimbat': (baza, {**parametri, 'e': str(int(parametri['e']) + 3600)}),
            'e nenumeric': (baza, {**parametri, 'e': 'x'}),
            'alta cale': ('/vault-file/raw/sub/doc.pdf', parametri),
            'alta sursa': (baza, {**parametri, 'src': 'asistent'}),
            'alta varianta': (baza, {**parametri, 'f': 'pdf'}),
        }
        for nume, (cale, p) in variante.items():
            with self.subTest(nume):
                r = self.get(cale, token=None, query_string=p)
                self.assertEqual(r.status_code, 403, r.get_data(as_text=True))
                self.assertIn(r.get_json()['code'], ('semnatura_invalida', 'link_expirat'))

    def test_semnatura_gresita_nu_cade_pe_sesiune(self):
        self.assertEqual(self.login().status_code, 200)
        self.assertEqual(self.get('/vault-file/raw/manual.pdf', token=None, query_string={'e': 1, 's': 'x'}).status_code, 403)
        self.assertEqual(self.get('/vault-file/raw/manual.pdf', token=None).status_code, 200, 'sesiunea singura merge')

    def test_cheia_semnaturii_nu_e_cheia_sesiunii(self):
        import hmac, hashlib
        with self.app_module.app.app_context():
            cheie = vault._cheie_semnare()
        self.assertNotEqual(cheie, self.app_module.app.secret_key)
        mesaj = '\n'.join(('f', 'vault', '', '9999999999', 'raw/manual.pdf')).encode()
        direct = hmac.new(self.app_module.app.secret_key if isinstance(self.app_module.app.secret_key, bytes)
                          else self.app_module.app.secret_key.encode(), mesaj, hashlib.sha256).hexdigest()
        r = self.get('/vault-file/raw/manual.pdf', token=None, query_string={'e': 9999999999, 's': direct})
        self.assertEqual(r.status_code, 403, 'HMAC cu cheia bruta nu e semnatura unui link')

    def test_cu_sesiune_raspunsul_de_fisier_nu_pune_cookie_nou(self):
        self.assertEqual(self.login().status_code, 200)
        for cale in ('/vault-file/raw/manual.pdf', '/pdfjs/web/viewer.html'):
            r = self.client.get(cale, headers={'Range': 'bytes=0-9'} if 'pdf' in cale else {})
            r.get_data()
            r.close()
            self.assertIn(r.status_code, (200, 206))
            self.assertNotIn('Set-Cookie', r.headers, cale)
            self.assertNotIn('Vary', r.headers, cale)
        r = self.client.get('/api/stats')
        self.assertIn('csrf_token', r.headers.get('Set-Cookie', ''), 'restul API-ului pastreaza cookie-ul CSRF')

    def test_autentificari(self):
        cale = '/vault-file/raw/manual.pdf'
        self.assertEqual(self.get(cale, token=None).status_code, 401)
        self.assertEqual(self.get(cale, token='gresit').status_code, 401)
        self.assertEqual(self.get(cale, token=DEVICE).status_code, 200)
        self.assertEqual(self.get(cale, token=FULL).status_code, 200)
        self.assertEqual(self.login().status_code, 200)
        self.assertEqual(self.get(cale, token=None).status_code, 200)

    def test_cai_refuzate(self):
        # `..`, componente ascunse, orice extensie, iesire din oglinda/raw, legaturi: (status dispozitiv, status sesiune/masina)
        tabel = (('raw/../../afara/scapa.pdf', 403, 403), ('raw/../oglinda/wiki/job/a.pdf', 403, 403),
                 ('raw/.ascuns/x.pdf', 403, 403), ('wiki/job/.x.pdf', 403, 403), ('wiki/job/note.txt', 200, 200),
                 ('wiki/job/.ascuns.txt', 403, 403), ('raw/manual.exe', 404, 404), ('wiki/job/program.exe', 200, 200),
                 ('wiki/job/Makefile', 200, 200), ('raw/desen.dwg', 200, 200), ('wiki/job/a.md', 200, 200),
                 ('wiki/personal/jurnal.json', 403, 200), ('raw/clienti/notite.txt', 403, 200), ('raw/clienti/nu-exista.txt', 403, 404),
                 ('tools/script.py', 403, 200), ('.git/config', 403, 403), ('.claude/regula.md', 403, 403),
                 ('wiki/job/scapa.pdf', 403, 403), ('.git/config.pdf', 403, 403),
                 ('tools/a.pdf', 403, 404), ('raw//manual.pdf', 200, 200), ('raw/nu-exista.pdf', 404, 404),
                 ('wiki/job', 404, 404))
        for rel, dispozitiv, masina in tabel:
            for token, asteptat in ((DEVICE, dispozitiv), (FULL, masina)):
                with self.subTest(rel=rel, token=token):
                    self.assertEqual(self.get('/vault-file/' + rel, token=token).status_code, asteptat, rel)
                    self.assertEqual(self.link(rel, token=token).status_code, asteptat, rel)
        self.assertEqual(self.login().status_code, 200)
        self.assertEqual(self.client.get('/vault-file/wiki/job/scapa.pdf').status_code, 403, 'si sesiunea: iese din oglinda')

    def test_nu_trebuie_limita_de_cereri(self):
        self.patch(self.app_module, 'RATE_LIMIT', 3)
        j = self.url('raw/manual.pdf')
        for _ in range(20):
            self.assertEqual(self.get(j['url'], token=None, headers={'Range': 'bytes=0-9'}).status_code, 206)
        coduri = [self.link('raw/manual.pdf').status_code for _ in range(5)]
        self.assertEqual(coduri, [200, 200, 200, 429, 429], 'rutele /api/ raman sub limita')

    def test_src_si_varianta_necunoscute(self):
        self.assertEqual(self.get('/vault-file/raw/manual.pdf', query_string={'src': 'alta'}).status_code, 400)
        self.assertEqual(self.get('/vault-file/raw/manual.pdf', query_string={'f': 'png'}).status_code, 400)
        self.assertEqual(self.get('/vault-file/raw/manual.pdf', query_string={'f': 'pdf'}).status_code, 400, 'un PDF nu se converteste')
        self.assertEqual(self.get('/api/vault/link', query_string={'path': 'raw/manual.pdf', 'src': 'x'}).status_code, 400)
        self.assertEqual(self.get('/api/vault/link').status_code, 400)


class DispozitivulDoarCiteste(CuOglinda):

    RUTE = ('/api/vault/tree', '/api/vault/note', '/api/vault/search', '/api/vault/term', '/api/vault/link',
            '/vault-file/raw/manual.pdf')

    def test_regula_pe_metode_si_pe_prefix(self):
        from utils import device_token_denied, _check_api_token
        for ruta in self.RUTE:
            for metoda in ('POST', 'PUT', 'PATCH', 'DELETE'):
                self.assertTrue(device_token_denied(metoda, ruta), (metoda, ruta))
            for metoda in ('GET', 'HEAD', 'OPTIONS'):
                self.assertFalse(device_token_denied(metoda, ruta), (metoda, ruta))
        self.assertFalse(device_token_denied('GET', '/pdfjs/web/viewer.html'))
        with self.app_module.app.test_request_context('/vault-file/raw/manual.pdf', method='POST',
                                                      headers={'Authorization': 'Bearer %s' % DEVICE}):
            self.assertFalse(_check_api_token())
        with self.app_module.app.test_request_context('/vault-file/raw/manual.pdf', method='POST',
                                                      headers={'Authorization': 'Bearer %s' % FULL}):
            self.assertTrue(_check_api_token())

    def test_nicio_scriere_nu_trece_cu_dispozitivul(self):
        for ruta in self.RUTE:
            for metoda in ('post', 'put', 'patch', 'delete'):
                with self.subTest(ruta=ruta, metoda=metoda):
                    r = getattr(self.client, metoda)(ruta, json={'x': 1}, headers=self.bearer(DEVICE))
                    self.assertIn(r.status_code, (401, 405))
        self.assertTrue(os.path.isfile(os.path.join(self.insync, 'manual.pdf')))


class Pdfjs(CuAplicatia):

    def get(self, cale, **kw):
        r = self.client.get(cale, **kw)
        r.get_data()
        r.close()
        return r

    def test_viewerul_se_serveste_public_cu_politica_lui(self):
        r = self.get('/pdfjs/web/viewer.html')
        self.assertEqual((r.status_code, r.headers['Content-Type'].split(';')[0]), (200, 'text/html'))
        csp = r.headers['Content-Security-Policy']
        self.assertIn("frame-ancestors 'self' capacitor://localhost https://localhost", csp)
        self.assertIn("script-src 'self' 'wasm-unsafe-eval'", csp)
        self.assertNotIn("'unsafe-inline'", csp)
        self.assertNotIn('X-Frame-Options', r.headers, 'ar bloca iframe-ul cross-origin din Android; frame-ancestors hotaraste')
        self.assertNotIn('Set-Cookie', r.headers)
        self.assertEqual(r.headers['Cache-Control'], 'no-cache')      # se revalideaza: poarta versiunea puntii
        self.assertEqual(self.get('/pdfjs/web/viewer.mjs').headers['Cache-Control'], 'public, max-age=86400')

    def test_viewerul_versioneaza_puntea_si_raspunde_304(self):
        r = self.get('/pdfjs/web/viewer.html')
        html = r.get_data(as_text=True)
        h = hashlib.sha256()
        for nume in ('torqa-bridge.js', 'torqa-bridge.css'):
            with open(os.path.join(vault.DIR_PDFJS, 'web', nume), 'rb') as fh:
                h.update(fh.read())
        v = h.hexdigest()[:12]
        self.assertIn(f'<script src="torqa-bridge.js?v={v}" type="module"></script>', html)
        self.assertIn(f'href="torqa-bridge.css?v={v}"', html)
        self.assertEqual(self.get(f'/pdfjs/web/torqa-bridge.js?v={v}').status_code, 200)
        etag = r.headers['ETag']
        self.assertEqual(self.get('/pdfjs/web/viewer.html', headers={'If-None-Match': etag}).status_code, 304)

    def test_x_frame_options_ramane_pe_celelalte_rute(self):
        for cale in ('/pdfjs-nu/web/viewer.html', '/api/vault/tree', '/vault-file/nu-exista.pdf', '/login'):
            self.assertEqual(self.get(cale).headers.get('X-Frame-Options'), 'DENY', cale)

    def test_tipurile_modulelor_si_wasm(self):
        for cale, tip in (('build/pdf.mjs', 'text/javascript'), ('build/pdf.worker.mjs', 'text/javascript'),
                          ('web/viewer.mjs', 'text/javascript'), ('web/viewer.css', 'text/css'),
                          ('web/wasm/qcms_bg.wasm', 'application/wasm'), ('web/locale/locale.json', 'application/json')):
            r = self.get('/pdfjs/' + cale)
            self.assertEqual((r.status_code, r.headers['Content-Type'].split(';')[0]), (200, tip), cale)
            self.assertEqual(r.headers['X-Content-Type-Options'], 'nosniff')

    def test_fisiere_pe_care_viewerul_le_cere_exista(self):
        html = self.get('/pdfjs/web/viewer.html').get_data(as_text=True)
        for ref in ('../build/pdf.mjs', 'viewer.css', 'viewer.mjs', 'locale/locale.json'):
            self.assertIn(ref, html)
            self.assertEqual(self.get('/pdfjs/web/' + ref).status_code, 200, ref)
        for ref in ('web/cmaps/Adobe-Japan1-UCS2.bcmap', 'web/standard_fonts/FoxitFixed.pfb', 'web/wasm/openjpeg.wasm'):
            self.assertEqual(self.get('/pdfjs/' + ref).status_code, 200, ref)

    def test_iesirea_din_folder_si_fisiere_lipsa(self):
        for cale in ('../../app.py', 'web/../../app.py', 'web/nu-exista.mjs', 'web', '%2e%2e/app.py'):
            self.assertEqual(self.get('/pdfjs/' + cale).status_code, 404, cale)

    def test_viewerul_citeste_file_pe_aceeasi_origine_si_page_search_phrase(self):
        mjs = self.get('/pdfjs/web/viewer.mjs').get_data(as_text=True)
        self.assertIn("file origin does not match viewer's", mjs)
        self.assertIn('params.get("phrase") === "true"', mjs)
        self.assertIn('params.has("search")', mjs)

    # ------------------------------------------------ puntea postMessage (vendor/pdfjs/web/torqa-bridge.js)

    def test_viewer_html_incarca_puntea_dupa_viewer_mjs(self):
        html = self.get('/pdfjs/web/viewer.html').get_data(as_text=True)
        script = re.search(r'<script src="torqa-bridge\.js\?v=[0-9a-f]{12}" type="module"></script>', html)
        self.assertIsNotNone(script, 'puntea lipseste sau nu e versionata')
        self.assertLess(html.index('src="viewer.mjs"'), script.start())  # modulele ruleaza in ordinea din document
        self.assertLess(html.index('href="viewer.css"'), html.index('href="torqa-bridge.css?v='))
        with open(os.path.join(vault.DIR_PDFJS, 'web', 'viewer.html'), encoding='utf-8') as fh:
            self.assertIn('<script src="torqa-bridge.js" type="module"></script>', fh.read())   # fisierul de pe disc ramane cel din README

    def test_puntea_se_serveste_cu_tipul_si_politica_viewerului(self):
        for cale, tip in (('web/torqa-bridge.js', 'text/javascript'), ('web/torqa-bridge.css', 'text/css')):
            r = self.get('/pdfjs/' + cale)
            self.assertEqual((r.status_code, r.headers['Content-Type'].split(';')[0]), (200, tip), cale)
            self.assertEqual(r.headers['X-Content-Type-Options'], 'nosniff')
            self.assertIn("script-src 'self'", r.headers['Content-Security-Policy'])
            self.assertNotIn('Set-Cookie', r.headers)

    def test_puntea_accepta_doar_originile_din_cors_py(self):
        from cors import ORIGINI
        js = self.get('/pdfjs/web/torqa-bridge.js').get_data(as_text=True)
        lista = re.search(r"const ORIGINI_PERMISE = \[(.*?)\];", js).group(1)
        self.assertEqual(set(re.findall(r"'([^']+)'", lista)), set(ORIGINI))
        # aceleasi origini pot incadra viewerul (`frame-ancestors`): lista din JS si politica din server nu se despart
        csp = self.get('/pdfjs/web/viewer.html').headers['Content-Security-Policy']
        ancestors = re.search(r"frame-ancestors ([^;]+)", csp).group(1).split()
        self.assertEqual(set(ancestors) - {"'self'"}, set(ORIGINI))

    @unittest.skipUnless(shutil.which('node'), 'node lipseste')
    def test_origine_parinte_executata_pe_valori_acceptate_si_respinse(self):
        # Ruleaza functia adevarata din torqa-bridge.js, cu un `window` de proba: un grep al listei n-ar prinde ca
        # `new URL('capacitor://localhost').origin` e "null".
        script = r"""
const fs = require('fs'), vm = require('vm');
const [, , fisier, viewer, cazuri] = process.argv;
const window = { location: { search: '', origin: viewer }, parent: {} };
const ctx = vm.createContext({ window, URLSearchParams, document: { documentElement: {} } });
vm.runInContext(fs.readFileSync(fisier, 'utf8'), ctx);
const out = {};
for (const [po, bridge] of JSON.parse(cazuri)) {
  window.location.search = '?bridge=' + bridge + '&po=' + encodeURIComponent(po);
  out[po + '|' + bridge] = vm.runInContext('origineParinte()', ctx);
}
window.location.search = '?bridge=1'; out['fara po'] = vm.runInContext('origineParinte()', ctx);
window.location.search = '?po=https%3A%2F%2Flocalhost'; out['fara bridge'] = vm.runInContext('origineParinte()', ctx);
window.location.search = '?bridge=1&po=https%3A%2F%2Flocalhost'; window.parent = window;
out['fara parinte'] = vm.runInContext('origineParinte()', ctx);
console.log(JSON.stringify(out));
"""
        acceptate = ['https://localhost', 'capacitor://localhost', 'https://pif.iupif.org']
        respinse = ['https://localhost/', 'https://localhost.evil.com', 'null', '', 'https://evil.com@localhost', 'http://localhost:4200',
                    'http://localhost', 'https://evil.com', 'HTTPS://localhost', 'https://localhost:443', ' https://localhost',
                    'https://pif.iupif.org/', 'capacitor://localhost/', 'https://localhost#x']
        cazuri = [[po, '1'] for po in acceptate + respinse] + [['https://localhost', '0']]
        r = subprocess.run(['node', '-e', script, 'x', os.path.join(vault.DIR_PDFJS, 'web', 'torqa-bridge.js'),
                            'https://pif.iupif.org', json.dumps(cazuri)], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        for po in acceptate:
            self.assertEqual(out[po + '|1'], po, po)
        for po in respinse:
            self.assertIsNone(out[po + '|1'], po)
        self.assertIsNone(out['https://localhost|0'])
        self.assertEqual((out['fara po'], out['fara bridge'], out['fara parinte']), (None, None, None))

    @unittest.skipUnless(shutil.which('node'), 'node lipseste')
    def test_spatiul_de_la_capat_executat_pe_valori_acceptate_si_respinse(self):
        # `end-space`: Torqa cere spatiu la capatul documentului, cat barele de pe ecranul telefonului; doar un numar de px, 0..600.
        script = r"""
const fs = require('fs'), vm = require('vm');
const [, , fisier, cazuri] = process.argv;
const window = { location: { search: '', origin: 'https://pif.iupif.org' }, parent: {} };
const ctx = vm.createContext({ window, URLSearchParams, document: { documentElement: {} } });
vm.runInContext(fs.readFileSync(fisier, 'utf8'), ctx);
ctx.cazuri = JSON.parse(cazuri);
ctx.cazuri.push(Infinity, NaN, undefined);
console.log(JSON.stringify(vm.runInContext('cazuri.map((c) => spatiuFinal(c))', ctx)));
"""
        cazuri = [184, 0, 600, 183.6, 0.4, -1, 601, '184', None, True, [184], {'px': 184}]
        r = subprocess.run(['node', '-e', script, 'x', os.path.join(vault.DIR_PDFJS, 'web', 'torqa-bridge.js'), json.dumps(cazuri)],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), [184, 0, 600, 184, 0, None, None, None, None, None, None, None, None, None, None])
        js = self.get('/pdfjs/web/torqa-bridge.js').get_data(as_text=True)
        comanda = re.search(r"'end-space'\(msg\) \{(.*?)\n    \},", js, re.S).group(1)
        self.assertIn("setProperty('--pdfViewer-padding-bottom', `${px}px`)", comanda)
        # variabila e a pdf.js: daca o redenumeste o versiune noua, comanda nu mai face nimic
        with open(os.path.join(vault.DIR_PDFJS, 'web', 'viewer.css'), encoding='utf-8') as fh:
            self.assertIn('padding-bottom: var(--pdfViewer-padding-bottom);', fh.read())

    @unittest.skipUnless(shutil.which('node'), 'node lipseste')
    def test_status_http_din_eroarea_pdfjs_doar_cifrele(self):
        # Torqa alege mesajul dupa cod (503 reincearca, 502/504/413 descarca originalul, 403 link nou); textul erorii are URL-ul semnat
        script = r"""
const fs = require('fs'), vm = require('vm');
const [, , fisier, cazuri] = process.argv;
const window = { location: { search: '', origin: 'https://pif.iupif.org' }, parent: {} };
const ctx = vm.createContext({ window, URLSearchParams, document: { documentElement: {} } });
vm.runInContext(fs.readFileSync(fisier, 'utf8'), ctx);
ctx.__c = JSON.parse(cazuri);
console.log(JSON.stringify(vm.runInContext('__c.map(statusHttp)', ctx)));
"""
        cazuri = ['Unexpected server response (503) while retrieving PDF "https://x/vault-file/a.docx?f=pdf&sig=s".',
                  'Unexpected server response (502) while retrieving PDF "u".', 'Unexpected server response (403) while retrieving PDF "u".',
                  'Unexpected server response (404) while retrieving PDF "u".', 'Invalid PDF structure.', '', None,
                  'Unexpected server response (200) while retrieving PDF "u".', 'server response (9999)']
        r = subprocess.run(['node', '-e', script, 'x', os.path.join(vault.DIR_PDFJS, 'web', 'torqa-bridge.js'), json.dumps(cazuri)],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), [503, 502, 403, 404, None, None, None, None, None])
        js = self.get('/pdfjs/web/torqa-bridge.js').get_data(as_text=True)
        self.assertIn("statusHttp(motiv)", js)                      # eroarea trimisa poarta codul, nu textul

    @unittest.skipUnless(shutil.which('node'), 'node lipseste')
    def test_zoomul_panoului_merge_pe_trepte(self):
        # din 59 % (A4 pe latimea panoului de 512 px) doua clicuri duc la 100 %, nu sase pasi de x1,1; la capete nu se mai misca
        script = r"""
const fs = require('fs'), vm = require('vm');
const [, , fisier, cazuri] = process.argv;
const window = { location: { search: '', origin: 'https://pif.iupif.org' }, parent: {} };
const ctx = vm.createContext({ window, URLSearchParams, document: { documentElement: {} } });
vm.runInContext(fs.readFileSync(fisier, 'utf8'), ctx);
ctx.__c = JSON.parse(cazuri);
console.log(JSON.stringify(vm.runInContext('__c.map(([s, d]) => trepteZoom(s, d))', ctx)));
"""
        cazuri = [[0.59, 1], [0.75, 1], [1, 1], [0.995, 1], [1.25, -1], [0.59, -1], [0.75, -1], [4, 1], [0.25, -1],
                  [0.2, 1], [6, -1], [0, 1], [None, 1]]
        r = subprocess.run(['node', '-e', script, 'x', os.path.join(vault.DIR_PDFJS, 'web', 'torqa-bridge.js'), json.dumps(cazuri)],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), [0.75, 1, 1.25, 1.25, 1, 0.5, 0.5, None, None, 0.25, 4, None, None])
        js = self.get('/pdfjs/web/torqa-bridge.js').get_data(as_text=True)
        self.assertIn('app.updateZoom(null, tinta / acum)', js)     # factorul pastreaza locul citit

    @unittest.skipUnless(shutil.which('node'), 'node lipseste')
    def test_fragment_pentru_foaia_de_pagini(self):
        # find-pages poarta un fragment din pagina, cu pozitia termenului in fragment (aplicatia il ingroasa)
        script = r"""
const fs = require('fs'), vm = require('vm');
const [, , fisier, cazuri] = process.argv;
const window = { location: { search: '', origin: 'https://pif.iupif.org' }, parent: {} };
const ctx = vm.createContext({ window, URLSearchParams, document: { documentElement: {} } });
vm.runInContext(fs.readFileSync(fisier, 'utf8'), ctx);
ctx.__c = JSON.parse(cazuri);
console.log(JSON.stringify(vm.runInContext('__c.map(([t, q]) => fragment(t, q))', ctx)));
"""
        lung = 'Inceput ' + 'cuvant ' * 30 + 'F07801 Motor overcurrent ' + 'coada ' * 30
        cazuri = [['Fault F07801 Drive: Motor overcurrent', 'f07801'], [lung, 'F07801'], ['Rampa de accelerare p1120', 'ACCELERARE'],
                  ['Protecția la suprasarcină', 'protectia'], ['nimic aici', 'F07801'], ['', 'x'], ['text', '']]
        r = subprocess.run(['node', '-e', script, 'x', os.path.join(vault.DIR_PDFJS, 'web', 'torqa-bridge.js'), json.dumps(cazuri)],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        for (text, q), f in zip(cazuri[:4], out[:4]):
            self.assertIsNotNone(f, q)
            gasit = f['snippet'][f['start']:f['start'] + f['length']]
            self.assertEqual(gasit.lower().replace('ț', 't').replace('ă', 'a'), q.lower(), (q, f))
            self.assertLessEqual(len(f['snippet']), 122)                 # FRAGMENT_MAX plus cele doua „…”
        self.assertTrue(out[1]['snippet'].startswith('…') and out[1]['snippet'].endswith('…'))
        self.assertEqual(out[4:], [None, None, None])

    def test_cod_se_cauta_ca_intreg_cuvant(self):
        # STO nu trebuie sa gaseasca „customer”, nici F0780 pe F07801; cuvintele obisnuite raman cautare in cuvant
        script = r"""
const fs = require('fs'), vm = require('vm');
const [, , fisier, cazuri] = process.argv;
const window = { location: { search: '', origin: 'https://pif.iupif.org' }, parent: {} };
const ctx = vm.createContext({ window, URLSearchParams, document: { documentElement: {} } });
vm.runInContext(fs.readFileSync(fisier, 'utf8'), ctx);
ctx.__c = JSON.parse(cazuri);
console.log(JSON.stringify(vm.runInContext(`({
  coduri: __c.coduri.map(q => pareCod(q)),
  fragmente: __c.fragmente.map(([t, q, i]) => fragment(t, q, i)),
})`, ctx)));
"""
        cazuri = {
            'coduri': ['STO', 'F07801', 'p0640', 'SS1', 'PROFINET', 'r0002[1]', 'overcurrent', 'flying restart', 'Sto', '', 'A' * 17],
            'fragmente': [['Dear customer, the STO function (STO) stops', 'STO', True],
                          ['Dear customer, the STO function', 'STO', False],
                          ['only customers here', 'STO', True],
                          ['F078011 then F07801.', 'F07801', True]],
        }
        r = subprocess.run(['node', '-e', script, 'x', os.path.join(vault.DIR_PDFJS, 'web', 'torqa-bridge.js'), json.dumps(cazuri)],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertEqual(out['coduri'], [True, True, True, True, True, True, False, False, False, False, False])
        intreg, in_cuvant, lipsa, dupa = out['fragmente']
        self.assertEqual(intreg['snippet'][intreg['start']:intreg['start'] + 3], 'STO')
        self.assertEqual(intreg['start'], 19)                      # nu „cu-sto-mer” de la pozitia 7
        self.assertEqual(in_cuvant['start'], 7)                    # fara `intreg`, ca inainte
        self.assertIsNone(lipsa)
        self.assertEqual(dupa['snippet'][dupa['start']:dupa['start'] + 6], 'F07801')
        self.assertEqual(dupa['start'], 13)

    def test_puntea_trimite_pagina_potrivirii_si_repeta_cautarea_din_url_pentru_coduri(self):
        js = self.get('/pdfjs/web/torqa-bridge.js').get_data(as_text=True)
        self.assertIn('mesaj.page = selectata.pageIdx + 1', js)
        self.assertIn("bus.on('findfromurlhash'", js)
        self.assertIn("entireWord: typeof msg.entireWord === 'boolean' ? msg.entireWord : pareCod(query)", js)

    def test_puntea_trimite_aplicatiei_doar_esc_si_ctrl_f_ctrl_j(self):
        js = self.get('/pdfjs/web/torqa-bridge.js').get_data(as_text=True)
        bloc = js[js.index('// ---- tastele aplicatiei ----'):js.index('// ---- atingerea paginii ----')]
        self.assertIn("window.addEventListener(\n    'keydown'", bloc)
        self.assertRegex(bloc, r"\},\s*true,\s*\);\s*$")  # faza de capture: inaintea scurtaturilor pdf.js
        self.assertIn("litera === 'f' || litera === 'j'", bloc)
        self.assertIn('e.stopImmediatePropagation()', bloc)
        self.assertIn("type: 'key'", bloc)
        self.assertNotIn('target', bloc)  # nimic din pagina, doar tasta si modificatorii

    def test_puntea_spune_cand_pdfjs_nu_porneste_in_browser(self):
        js = self.get('/pdfjs/web/torqa-bridge.js').get_data(as_text=True)
        bloc = js[js.index('// ---- pornirea care nu reuseste ----'):js.index('const parinte = origineParinte();')]
        self.assertIn("window.addEventListener('error', laEroare)", bloc)
        self.assertIn("window.addEventListener('unhandledrejection', laEroare)", bloc)
        self.assertIn('setTimeout(spune, PORNIRE_MAX_MS)', bloc)
        self.assertIn("posteaza({ type: 'error', code: 'engine', message: MESAJE_EROARE.engine }, po)", bloc)
        self.assertIn('if (!app || !app.initializedPromise)', bloc)  # un viewer.mjs care n-a rulat deloc
        self.assertIn('clearTimeout(ceas)', bloc)  # pornirea reusita anuleaza asteptarea
        self.assertNotIn('event.', bloc)  # nimic din eroare sau din pagina nu pleaca spre aplicatie
        intrare = js[js.index('const parinte = origineParinte();'):]
        self.assertLess(intrare.index('pazestePornirea(parinte)'), intrare.index('porneste(parinte)'))

    def test_puntea_verifica_sursa_si_originea_si_nu_posteaza_cu_stea(self):
        js = self.get('/pdfjs/web/torqa-bridge.js').get_data(as_text=True)
        self.assertIn('event.source !== window.parent || event.origin !== po', js)
        self.assertIn("params.get('bridge') !== '1'", js)
        self.assertNotRegex(js, r"postMessage\([^)]*['\"]\*['\"]")
        self.assertEqual(len(re.findall(r"postMessage\(", js)), 1)  # o singura iesire, prin `trimite`, cu tinta explicita

    def test_puntea_nu_ascunde_nimic_fara_clasa_pusa_de_script(self):
        css = self.get('/pdfjs/web/torqa-bridge.css').get_data(as_text=True)
        selectori = re.findall(r"^([^\s/}][^{]*)\{", css, re.M)
        self.assertEqual(len(selectori), 2)
        for selector in selectori:
            self.assertTrue(selector.startswith('html.torqaBridge '), selector)

    def test_csp_torqa_are_frame_src_si_font_src(self):
        r = self.get('/torqa/nu-exista.js')
        csp = dict(d.strip().split(' ', 1) for d in r.headers['Content-Security-Policy'].split(';') if d.strip())
        self.assertEqual(csp['frame-src'], "'self'")
        self.assertEqual(csp['font-src'], "'self' data:")


class BibliotecaVendor(CuAplicatia):
    """KaTeX si Mermaid vendorizate (`vendor/katex/`, `vendor/mermaid/`), servite ca `/pdfjs/`."""

    PERECHI = (('/katex/katex.min.js', 'text/javascript'), ('/katex/katex.min.css', 'text/css'),
               ('/katex/contrib/auto-render.min.js', 'text/javascript'), ('/katex/fonts/KaTeX_Main-Regular.woff2', 'font/woff2'),
               ('/katex/LICENSE', 'application/octet-stream'), ('/mermaid/mermaid.min.js', 'text/javascript'))

    def get(self, cale, **kw):
        r = self.client.get(cale, **kw)
        r.get_data()
        r.close()
        return r

    def test_tipuri_nosniff_cache_fara_cookie(self):
        for cale, tip in self.PERECHI:
            r = self.get(cale)
            self.assertEqual((r.status_code, r.headers['Content-Type'].split(';')[0]), (200, tip), cale)
            self.assertEqual(r.headers['X-Content-Type-Options'], 'nosniff', cale)
            self.assertEqual(r.headers['Cache-Control'], 'public, max-age=604800', cale)
            self.assertIn('ETag', r.headers)
            self.assertNotIn('Set-Cookie', r.headers, cale)

    def test_cu_sesiune_nu_pune_cookie_si_nici_vary_cookie(self):
        self.assertEqual(self.login().status_code, 200)
        for cale, _ in self.PERECHI:
            r = self.get(cale)
            self.assertEqual(r.status_code, 200, cale)
            self.assertNotIn('Set-Cookie', r.headers, cale)
            self.assertNotIn('Cookie', r.headers.get('Vary', ''), cale)

    def test_publice_si_pentru_tokenul_de_dispozitiv(self):
        for cale, _ in self.PERECHI:
            self.assertEqual(self.get(cale, headers={'Authorization': 'Bearer ' + DEVICE}).status_code, 200, cale)
        from utils import device_token_denied
        self.assertFalse(device_token_denied('GET', '/katex/katex.min.js'))

    def test_conditional_304(self):
        r = self.get('/katex/katex.min.css')
        r2 = self.get('/katex/katex.min.css', headers={'If-None-Match': r.headers['ETag']})
        self.assertEqual(r2.status_code, 304)

    def test_iesirea_din_folder_si_fisiere_lipsa(self):
        for baza in ('katex', 'mermaid'):
            for cale in ('../../app.py', '../pdfjs/web/viewer.html', 'fonts/../../../app.py', '%2e%2e/app.py', '%2e%2e%2f%2e%2e%2fapp.py',
                         '..%5c..%5capp.py', 'nu-exista.js', 'fonts', '', '.', '/etc/passwd', 'a\x00.js'):
                self.assertEqual(self.get('/%s/%s' % (baza, cale), follow_redirects=True).status_code, 404, (baza, cale))
        self.assertEqual(self.get('/katex/mermaid.min.js').status_code, 404, 'fiecare isi are folderul')

    def test_legatura_simbolica_nu_scoate_din_folder(self):
        with tempfile.TemporaryDirectory() as d:
            afara = os.path.join(d, 'afara.js')
            with open(afara, 'w') as fh:
                fh.write('x')
            os.makedirs(os.path.join(d, 'biblioteca'))
            os.symlink(afara, os.path.join(d, 'biblioteca', 'leg.js'))
            with open(os.path.join(d, 'biblioteca', 'bun.js'), 'w') as fh:
                fh.write('ok')
            with mock.patch.object(vault, 'DIR_KATEX', os.path.join(d, 'biblioteca')):
                self.assertEqual(self.get('/katex/leg.js').status_code, 404)
                self.assertEqual(self.get('/katex/bun.js').status_code, 200)

    def test_cors_doar_pentru_originile_aplicatiei(self):
        from cors import ORIGINI
        self.assertEqual(set(ORIGINI), {'https://localhost', 'capacitor://localhost'})
        for cale, _ in self.PERECHI:
            for origine in sorted(ORIGINI):
                r = self.get(cale, headers={'Origin': origine})
                self.assertEqual(r.headers.get('Access-Control-Allow-Origin'), origine, (cale, origine))
                self.assertIn('Origin', r.headers['Vary'])
                self.assertNotIn('Access-Control-Allow-Credentials', r.headers)
            for origine in ('https://evil.com', 'null', 'http://localhost', 'https://localhost.evil.com', 'https://localhost/', '*', ''):
                r = self.get(cale, headers={'Origin': origine})
                self.assertNotIn('Access-Control-Allow-Origin', r.headers, (cale, origine))
                self.assertIn('Origin', r.headers['Vary'])
            r = self.get(cale)
            self.assertNotIn('Access-Control-Allow-Origin', r.headers)
            self.assertIn('Origin', r.headers['Vary'], 'un cache nu da raspunsul fara CORS unei origini permise')

    def test_cors_si_pe_404_ca_sa_nu_para_eroare_de_retea(self):
        r = self.get('/katex/fonts/nu-exista.woff2', headers={'Origin': 'https://localhost'})
        self.assertEqual((r.status_code, r.headers.get('Access-Control-Allow-Origin')), (404, 'https://localhost'))

    def test_pdfjs_nu_primeste_cors(self):
        r = self.get('/pdfjs/web/viewer.html', headers={'Origin': 'https://localhost'})
        self.assertNotIn('Access-Control-Allow-Origin', r.headers)

    def test_css_trimite_la_fonturi_care_exista(self):
        with open(os.path.join(vault.DIR_KATEX, 'katex.min.css'), encoding='utf-8') as fh:
            css = fh.read()
        woff2 = set(re.findall(r'url\((fonts/[^)]+\.woff2)\)', css))
        self.assertEqual(len(woff2), 20)
        for f in woff2:
            self.assertEqual(self.get('/katex/' + f).status_code, 200, f)

    def test_versiunile_din_readme_sunt_cele_din_fisiere(self):
        for biblioteca, fisier, nume in (('katex', 'katex.min.js', 'katex'), ('mermaid', 'mermaid.min.js', 'mermaid')):
            baza = os.path.join(vault.DIR_VENDOR, biblioteca)
            with open(os.path.join(baza, 'README.md'), encoding='utf-8') as fh:
                readme = fh.read()
            ver = re.search(r'\*\*%s (\d+\.\d+\.\d+)\*\*' % nume, readme).group(1)
            self.assertIn('npm pack %s@%s' % (nume, ver), readme)
            self.assertRegex(readme, r'sha512-[A-Za-z0-9+/]{86}==')
            self.assertRegex(readme, r'Publicat pe npm: \d{4}-\d\d-\d\d; luat: \d{4}-\d\d-\d\d')
            with open(os.path.join(baza, fisier), encoding='utf-8') as fh:
                self.assertIn(ver, fh.read(), '%s: versiunea din README nu e in fisier' % nume)
            self.assertTrue(os.path.isfile(os.path.join(baza, 'LICENSE')))
            with open(os.path.join(baza, 'LICENSE'), encoding='utf-8') as fh:
                self.assertIn('MIT', fh.read())


# =============================================================== Office si atasamente

def soffice_fals(scrie_pdf=True, cod=0, pauza=0.0, urma=None):
    """Inlocuitor pentru `vault._executa_soffice`: numara apelurile, masoara cate ruleaza deodata si scrie `in.pdf`."""
    stare = {'apeluri': [], 'acum': 0, 'max': 0}
    zavor = threading.Lock()

    def fals(cmd, cwd, env, timeout):
        with zavor:
            stare['acum'] += 1
            stare['max'] = max(stare['max'], stare['acum'])
            stare['apeluri'].append({'cmd': cmd, 'cwd': cwd, 'env': env, 'timeout': timeout})
        try:
            if pauza:
                time.sleep(pauza)
            if urma:
                raise urma
            if scrie_pdf:
                with open(os.path.join(cmd[cmd.index('--outdir') + 1], 'in.pdf'), 'wb') as fh:
                    fh.write(b'%PDF-1.7\nconvertit ' + cmd[-1].encode())
            return cod, 'avertisment'
        finally:
            with zavor:
                stare['acum'] -= 1
    return fals, stare


class Office(CuOglinda):

    def setUp(self):
        super().setUp()
        self.cache = os.path.join(self.dir_temp(), 'vault-cache')
        self.patch(vault, 'DIR_CACHE', self.cache)
        self.patch(vault, '_gaseste_soffice', lambda: '/usr/bin/soffice-fals')
        self.patch(vault, '_ambalaj_disponibil', lambda: (None, None))         # fara systemd-run si fara timeout: comanda goala
        self.patch(vault, '_runtime_dir', lambda: None)

    def conversie(self, fals):
        self.patch(vault, '_executa_soffice', fals)

    def url_pdf(self, path='raw/clienti/plan.docx', token=FULL):
        r = self.link(path, token=token)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def test_linkul_unui_document_office_da_pdf_si_original(self):
        j = self.url_pdf('wiki/job/raport.docx')
        self.assertTrue(j['converted'] and j['conversion_available'])
        self.assertIn('&f=pdf', j['url'])
        self.assertNotIn('f=pdf', j['original_url'])
        self.assertEqual((j['ext'], j['name']), ('docx', 'raport.docx'))

    def test_originalul_office_e_atasament_si_pdf_ul_e_inline(self):
        fals, _ = soffice_fals()
        self.conversie(fals)
        j = self.url_pdf('wiki/job/raport.docx')
        r = self.get(j['original_url'], token=None)
        self.assertEqual((r.status_code, r.data), (200, DOCX))
        self.assertEqual(r.headers['Content-Disposition'], "attachment; filename*=UTF-8''raport.docx")
        self.assertEqual(r.headers['Content-Type'],
                         'application/vnd.openxmlformats-officedocument.wordprocessingml.document')
        r = self.get(j['url'], token=None)
        self.assertEqual((r.status_code, r.headers['Content-Type']), (200, 'application/pdf'))
        self.assertEqual(r.headers['Content-Disposition'], "inline; filename*=UTF-8''raport.pdf")
        self.assertTrue(r.data.startswith(b'%PDF-'))

    def test_comanda_soffice_profil_separat_cache_in_afara_oglinzii(self):
        fals, stare = soffice_fals()
        self.conversie(fals)
        self.assertEqual(self.get(self.url_pdf()['url'], token=None).status_code, 200)
        ap = stare['apeluri'][0]
        cmd = ap['cmd']
        self.assertEqual(cmd[0], '/usr/bin/soffice-fals')
        self.assertTrue(cmd[1].startswith('-env:UserInstallation=file://'))
        self.assertIn(os.path.join(self.cache, 'lo-profil').replace(os.sep, '/'), cmd[1])
        for opt in ('--headless', '--norestore', '--convert-to'):
            self.assertIn(opt, cmd)
        self.assertEqual(cmd[cmd.index('--convert-to') + 1], 'pdf')
        self.assertTrue(cmd[-1].endswith('in.docx'), 'nume fix, nu numele din vault')
        self.assertEqual(ap['timeout'], vault.TIMEOUT_CONVERSIE + vault.MARJA_TIMEOUT)
        self.assertEqual(ap['env']['HOME'], os.path.join(self.cache, 'lo-acasa'))
        for secret in ('PIF_API_TOKEN', 'PIF_DEVICE_TOKEN', 'PIF_DASHBOARD_PIN'):
            self.assertNotIn(secret, ap['env'])
        self.assertFalse(os.path.realpath(self.cache).startswith(os.path.realpath(self.vault) + os.sep))
        self.assertEqual([n for n in os.listdir(self.cache) if n.endswith('.pdf')][0][-8:], 'docx.pdf')
        self.assertEqual([n for n in os.listdir(self.cache) if n.startswith('.conv-')], [], 'directorul de lucru se sterge')

    def test_foaia_de_calcul_iese_o_pagina_cat_tabelul(self):
        fals, stare = soffice_fals()
        self.conversie(fals)
        scrie(self.insync, 'clienti/lista.xlsx', b'PK foaie')
        self.assertEqual(self.get(self.url_pdf('raw/clienti/lista.xlsx')['url'], token=None).status_code, 200)
        cmd = stare['apeluri'][0]['cmd']
        self.assertEqual(cmd[cmd.index('--convert-to') + 1], vault.FILTRU_FOAIE)
        self.assertEqual(len(stare['apeluri']), 1)
        self.assertEqual([n for n in os.listdir(self.cache) if n.endswith('.pdf')][0][-15:], '-xlsx-foaie.pdf')

    def test_foaia_lunga_se_reface_pe_pagini_obisnuite(self):
        apeluri = []

        def fals(cmd, cwd, env, timeout):
            filtru = cmd[cmd.index('--convert-to') + 1]
            apeluri.append(filtru)
            cutie = b'/MediaBox[0 0 90.2 12802.5]' if filtru == vault.FILTRU_FOAIE else b'/MediaBox [0 0 595.3 841.9]'
            with open(os.path.join(cmd[cmd.index('--outdir') + 1], 'in.pdf'), 'wb') as fh:
                fh.write(b'%PDF-1.7\n<< /Type /Page ' + cutie + b' >>')
            return 0, ''
        self.conversie(fals)
        scrie(self.insync, 'clienti/mare.csv', b'a,b\n' * 50)
        r = self.get(self.url_pdf('raw/clienti/mare.csv')['url'], token=None)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(apeluri, [vault.FILTRU_FOAIE, 'pdf'])
        self.assertIn(b'841.9', r.data)

    def soffice_care_moare_direct(self, odf_bun=True, pdf_din_odf_bun=True):
        """soffice care moare (134, fara PDF) la exportul direct al originalului `in.<ext>`; `--convert-to ods|odt|odp` scrie
        `in.<odf>` (odf_bun), iar exportul din fisierul ODF scrie PDF-ul (pdf_din_odf_bun). Intoarce (fals, apeluri)."""
        apeluri = []

        def fals(cmd, cwd, env, timeout):
            filtru, sursa = cmd[cmd.index('--convert-to') + 1], os.path.basename(cmd[-1])
            outdir = cmd[cmd.index('--outdir') + 1]
            apeluri.append((filtru, sursa))
            if filtru in ('ods', 'odt', 'odp'):
                if not odf_bun:
                    return 134, 'Fatal exception: Signal 6'
                with open(os.path.join(outdir, 'in.' + filtru), 'wb') as fh:
                    fh.write(b'PK odf')
                return 0, ''
            if sursa.split('.')[-1] in ('ods', 'odt', 'odp') and pdf_din_odf_bun:
                with open(os.path.join(outdir, 'in.pdf'), 'wb') as fh:
                    fh.write(b'%PDF-1.7\ndin ' + sursa.encode())
                return 0, ''
            with open(os.path.join(outdir, '.~lock.in.pdf#'), 'wb') as fh:      # ce lasa un soffice mort
                fh.write(b'lock')
            return 134, 'Fatal exception: Signal 6'
        return fals, apeluri

    def test_foaia_pe_care_soffice_moare_direct_se_converteste_prin_ods(self):
        fals, apeluri = self.soffice_care_moare_direct()
        self.conversie(fals)
        scrie(self.insync, 'clienti/bife.xlsx', b'PK bife')
        r = self.get(self.url_pdf('raw/clienti/bife.xlsx')['url'], token=None)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertIn(b'din in.ods', r.data)
        self.assertEqual(apeluri, [(vault.FILTRU_FOAIE, 'in.xlsx'), ('ods', 'in.xlsx'), (vault.FILTRU_FOAIE, 'in.ods')])
        self.assertEqual([n for n in os.listdir(self.cache) if n.endswith('.pdf')][0][-15:], '-xlsx-foaie.pdf')
        self.assertEqual([n for n in os.listdir(self.cache) if n.endswith('.fail') or n.startswith('.conv-')], [])

    def test_ruta_odf_pe_fiecare_familie_si_niciuna_pentru_odf_si_csv(self):
        for nume, asteptat in (('raport.docx', [('pdf', 'in.docx'), ('odt', 'in.docx'), ('pdf', 'in.odt')]),
                               ('vechi.doc', [('pdf', 'in.doc'), ('odt', 'in.doc'), ('pdf', 'in.odt')]),
                               ('slide.pptx', [('pdf', 'in.pptx'), ('odp', 'in.pptx'), ('pdf', 'in.odp')]),
                               ('lista.ods', [(vault.FILTRU_FOAIE, 'in.ods')]),
                               ('text.odt', [('pdf', 'in.odt')]),
                               ('tabel.csv', [(vault.FILTRU_FOAIE, 'in.csv')])):
            with self.subTest(nume=nume):
                fals, apeluri = self.soffice_care_moare_direct()
                self.conversie(fals)
                scrie(self.insync, 'clienti/' + nume, b'PK ' + nume.encode())
                r = self.get(self.url_pdf('raw/clienti/' + nume)['url'], token=None)
                self.assertEqual(apeluri, asteptat)     # ODF-ul si csv-ul: un singur apel, fara ruta a doua
                if len(asteptat) == 3:
                    self.assertEqual(r.status_code, 200)
                elif nume.endswith('.csv'):
                    self.assertEqual((r.status_code, r.get_json()['code']), (502, 'conversie_esuata'))

    def test_ruta_odf_care_pica_lasa_502_si_marcajul(self):
        for kw, nr in (({'odf_bun': False}, 2), ({'pdf_din_odf_bun': False}, 3)):
            with self.subTest(kw=kw):
                fals, apeluri = self.soffice_care_moare_direct(**kw)
                self.conversie(fals)
                nume = 'clienti/rau-%d.xlsx' % nr
                scrie(self.insync, nume, b'PK rau ' + str(kw).encode())
                url = self.url_pdf('raw/' + nume)['url']
                r = self.get(url, token=None)
                self.assertEqual((r.status_code, r.get_json()['code']), (502, 'conversie_esuata'))
                self.assertEqual(len(apeluri), nr)
                self.assertEqual(self.get(url, token=None).status_code, 502)
                self.assertEqual(len(apeluri), nr, 'marcajul tine si ruta ODF: nici soffice, nici lock')
        self.assertEqual([n for n in os.listdir(self.cache) if n.endswith('.pdf') or n.startswith('.conv-')], [])

    NS = (b' xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
          b' xmlns:x14="http://schemas.microsoft.com/office/spreadsheetml/2009/9/main"'
          b' xmlns:xm="http://schemas.microsoft.com/office/excel/2006/main"')
    FOAIE_CU_FC = (b'<worksheet' + NS + b'><sheetData><row r="1"><c r="A1" t="b"><v>1</v></c></row></sheetData>'
                   b'<conditionalFormatting sqref="A1:A9"><cfRule type="expression" dxfId="0" priority="1"><formula>A1=TRUE</formula>'
                   b'</cfRule></conditionalFormatting><extLst><ext uri="{78C0D931-6437-407d-A8EE-F0AAD7539E65}"><x14:conditionalFormattings>'
                   b'<x14:conditionalFormatting><xm:sqref>A1</xm:sqref></x14:conditionalFormatting></x14:conditionalFormattings></ext></extLst>'
                   b'</worksheet>')

    def xlsx_cu_fc(self):
        return zip_cu(('[Content_Types].xml', b'<Types/>'), ('xl/styles.xml', b'<styleSheet><dxfs count="1"/></styleSheet>'),
                      ('xl/worksheets/sheet1.xml', self.FOAIE_CU_FC), ('xl/worksheets/sheet2.xml', b'<worksheet/>'))

    def test_foaia_care_moare_si_pe_ods_se_reia_fara_formatarea_conditionata(self):
        mort, apeluri = self.soffice_care_moare_direct(pdf_din_odf_bun=False)
        vazut = {}

        def fals(cmd, cwd, env, timeout):
            sursa = cmd[-1]
            if os.path.basename(os.path.dirname(sursa)) != 'fara-fc':
                return mort(cmd, cwd, env, timeout)
            apeluri.append((cmd[cmd.index('--convert-to') + 1], 'fara-fc/' + os.path.basename(sursa)))
            with zipfile.ZipFile(sursa) as z:
                vazut.update({n: z.read(n) for n in z.namelist()})
            with open(os.path.join(cmd[cmd.index('--outdir') + 1], 'in.pdf'), 'wb') as fh:
                fh.write(b'%PDF-1.7\nfara fc')
            return 0, ''
        self.conversie(fals)
        scrie(self.insync, 'clienti/montaj.xlsx', self.xlsx_cu_fc())
        r = self.get(self.url_pdf('raw/clienti/montaj.xlsx')['url'], token=None)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertIn(b'fara fc', r.data)
        self.assertEqual(apeluri, [(vault.FILTRU_FOAIE, 'in.xlsx'), ('ods', 'in.xlsx'), (vault.FILTRU_FOAIE, 'in.ods'),
                                   (vault.FILTRU_FOAIE, 'fara-fc/in.xlsx')])
        self.assertNotIn(b'onditionalFormatting', vazut['xl/worksheets/sheet1.xml'])
        self.assertIn(b'<c r="A1" t="b"><v>1</v></c>', vazut['xl/worksheets/sheet1.xml'], 'valorile raman')
        self.assertEqual(vazut['xl/styles.xml'], b'<styleSheet><dxfs count="1"/></styleSheet>')
        self.assertEqual([n for n in os.listdir(self.cache) if n.endswith('.fail') or n.startswith('.conv-')], [])

    def test_copia_fara_fc(self):
        d = self.dir_temp()
        sursa, dest = os.path.join(d, 'a.xlsx'), os.path.join(d, 'b.xlsx')
        with open(sursa, 'wb') as fh:
            fh.write(self.xlsx_cu_fc())
        self.assertTrue(vault._copie_fara_fc(sursa, dest))
        with zipfile.ZipFile(dest) as z:
            self.assertEqual(z.namelist(), ['[Content_Types].xml', 'xl/styles.xml', 'xl/worksheets/sheet1.xml', 'xl/worksheets/sheet2.xml'])
            foaie = z.read('xl/worksheets/sheet1.xml')
        self.assertEqual(foaie, b'<worksheet' + self.NS + b'><sheetData><row r="1"><c r="A1" t="b"><v>1</v></c></row></sheetData>'
                                b'<extLst><ext uri="{78C0D931-6437-407d-A8EE-F0AAD7539E65}"></ext></extLst></worksheet>')
        ElementTree.fromstring(foaie)                                     # ramane XML bine format
        for nume, continut in (('fara-fc.xlsx', zip_cu(('xl/worksheets/sheet1.xml', b'<worksheet/>'))), ('stricat.xlsx', b'PK nu e zip'),
                               ('deflate-stricat.xlsx', self.xlsx_cu_deflate_stricat())):
            with self.subTest(nume=nume):
                cale, iesire = os.path.join(d, nume), os.path.join(d, 'out-' + nume)
                with open(cale, 'wb') as fh:
                    fh.write(continut)
                self.assertFalse(vault._copie_fara_fc(cale, iesire))
                self.assertFalse(os.path.exists(iesire), 'fara copie')
        self.patch(vault, 'MAX_DESPACHETAT_FC', 100)
        self.assertFalse(vault._copie_fara_fc(sursa, os.path.join(d, 'mare.xlsx')), 'peste plafonul despachetat: nicio copie')
        self.assertFalse(os.path.exists(os.path.join(d, 'mare.xlsx')))

    def test_formele_formatarii_conditionate(self):
        for intrare, iesire in (
                (b'<w><conditionalFormatting sqref="A1"/><dataValidations count="1"><dataValidation sqref="B1"/></dataValidations>'
                 b'<conditionalFormatting sqref="C1"><cfRule type="expression" priority="1"><formula>C1</formula></cfRule>'
                 b'</conditionalFormatting></w>',
                 b'<w><dataValidations count="1"><dataValidation sqref="B1"/></dataValidations></w>'),     # forma goala nu inghite nimic
                (b'<x:w xmlns:x="u"><x:conditionalFormatting sqref="A1"><x:cfRule/></x:conditionalFormatting><x:c/></x:w>',
                 b'<x:w xmlns:x="u"><x:c/></x:w>'),                                                         # prefix pe spatiul principal
                (b'<w xmlns:z="u"><ext><z:conditionalFormattings><z:conditionalFormatting/></z:conditionalFormattings></ext>'
                 b'<conditionalFormatting>\n<cfRule/></conditionalFormatting ></w>',
                 b'<w xmlns:z="u"><ext></ext></w>'),                                                        # alt prefix x14, fara atribute
                (b'<w><conditionalFormattingX/><c/></w>', b'<w><conditionalFormattingX/><c/></w>')):       # alt element, neatins
            with self.subTest(intrare=intrare):
                self.assertEqual(vault._RE_FC.sub(b'', intrare), iesire)
                ElementTree.fromstring(iesire)

    def test_zipul_stricat_dupa_ruta_odf_da_502_si_marcaj(self):
        fals, apeluri = self.soffice_care_moare_direct(pdf_din_odf_bun=False)
        self.conversie(fals)
        scrie(self.insync, 'clienti/stricat.xlsx', self.xlsx_cu_deflate_stricat())
        url = self.url_pdf('raw/clienti/stricat.xlsx')['url']
        r = self.get(url, token=None)
        self.assertEqual((r.status_code, r.get_json()['code']), (502, 'conversie_esuata'))
        self.assertEqual(len(apeluri), 3, 'direct, ods, pdf din ods; fara a patra incercare')
        self.assertEqual(len([n for n in os.listdir(self.cache) if n.endswith('.fail')]), 1)
        self.assertEqual(self.get(url, token=None).status_code, 502)
        self.assertEqual(len(apeluri), 3, 'marcajul tine: soffice nu se reia')

    def test_timeoutul_pe_ultima_incercare_da_504(self):
        mort, apeluri = self.soffice_care_moare_direct(pdf_din_odf_bun=False)

        def fals(cmd, cwd, env, timeout):
            if os.path.basename(os.path.dirname(cmd[-1])) == 'fara-fc':
                raise subprocess.TimeoutExpired('soffice', 60)
            return mort(cmd, cwd, env, timeout)
        self.conversie(fals)
        scrie(self.insync, 'clienti/lent-fc.xlsx', self.xlsx_cu_fc())
        r = self.get(self.url_pdf('raw/clienti/lent-fc.xlsx')['url'], token=None)
        self.assertEqual((r.status_code, r.get_json()['code']), (504, 'conversie_timeout'))
        self.assertEqual([n for n in os.listdir(self.cache) if n.endswith('.pdf') or n.startswith('.conv-')], [])

    def xlsx_cu_deflate_stricat(self):
        """Un xlsx cu formatare conditionata al carui sheet1.xml are fluxul deflate stricat: `read` da zlib.error."""
        brut = bytearray(self.xlsx_cu_fc())
        z = zipfile.ZipFile(io.BytesIO(bytes(brut)))
        m = z.getinfo('xl/worksheets/sheet1.xml')
        inceput = m.header_offset + 30 + len(m.filename.encode()) + len(m.extra)
        for i in range(inceput + 2, inceput + min(m.compress_size, 40)):
            brut[i] ^= 0xA5
        return bytes(brut)

    def test_timeoutul_direct_nu_incearca_ruta_odf(self):
        fals, stare = soffice_fals(urma=subprocess.TimeoutExpired('soffice', 60))
        self.conversie(fals)
        scrie(self.insync, 'clienti/lent.xlsx', b'PK lent')
        r = self.get(self.url_pdf('raw/clienti/lent.xlsx')['url'], token=None)
        self.assertEqual((r.status_code, r.get_json()['code']), (504, 'conversie_timeout'))
        self.assertEqual(len(stare['apeluri']), 1)

    def test_documentul_word_ramane_pe_pagini_si_raportul_paginii(self):
        d = self.dir_temp()
        for nume, cutie, lunga in (('lat.pdf', b'/MediaBox[0 0 444 255]', False), ('a4.pdf', b'/MediaBox [ 0 0 595.3 841.9 ]', False),
                                   ('fasie.pdf', b'/MediaBox[0 0 90.2 12802.5]', True), ('fara.pdf', b'', False)):
            cale = os.path.join(d, nume)
            with open(cale, 'wb') as fh:
                fh.write(b'%PDF-1.7\n' + cutie)
            self.assertEqual(vault._pagina_prea_lunga(cale), lunga, nume)
        self.assertEqual(vault._nume_cache('ab', 'docx'), 'ab-g2-docx.pdf')
        self.assertEqual(vault._nume_cache('ab', 'ods'), 'ab-g2-ods-foaie.pdf')

    def test_cache_pe_sha256(self):
        fals, stare = soffice_fals()
        self.conversie(fals)
        a = self.url_pdf('raw/clienti/plan.docx')
        scrie(self.insync, 'copie/alt-nume.docx', DOCX)                       # acelasi continut, alta cale
        b = self.url_pdf('raw/copie/alt-nume.docx')
        for j in (a, a, b):
            self.assertEqual(self.get(j['url'], token=None).status_code, 200)
        self.assertEqual(len(stare['apeluri']), 1)
        scrie(self.insync, 'copie/alt-nume.docx', DOCX + b'schimbat')           # continut nou: reconvertit
        self.assertEqual(self.get(self.url_pdf('raw/copie/alt-nume.docx')['url'], token=None).status_code, 200)
        self.assertEqual(len(stare['apeluri']), 2)

    def test_o_singura_conversie_odata(self):
        fals, stare = soffice_fals(pauza=0.15)
        self.conversie(fals)
        urls = []
        for i in range(4):
            scrie(self.insync, 'multi/d%d.docx' % i, DOCX + bytes([i]))
            urls.append(self.url_pdf('raw/multi/d%d.docx' % i)['url'])
        coduri = []

        def cere(url):
            client = self.app_module.app.test_client()
            r = client.get(url)
            r.get_data()
            r.close()
            coduri.append(r.status_code)
        fire = [threading.Thread(target=cere, args=(u,)) for u in urls]
        [f.start() for f in fire]
        [f.join(30) for f in fire]
        self.assertEqual(sorted(coduri), [200] * 4)
        self.assertEqual((len(stare['apeluri']), stare['max']), (4, 1))

    def test_aceeasi_conversie_cerita_de_doua_ori_odata_ruleaza_o_data(self):
        fals, stare = soffice_fals(pauza=0.2)
        self.conversie(fals)
        url = self.url_pdf()['url']
        coduri = []

        def cere():
            r = self.app_module.app.test_client().get(url)
            r.get_data()
            r.close()
            coduri.append(r.status_code)
        fire = [threading.Thread(target=cere) for _ in range(3)]
        [f.start() for f in fire]
        [f.join(30) for f in fire]
        self.assertEqual((sorted(coduri), len(stare['apeluri'])), ([200, 200, 200], 1))

    def test_fara_soffice_501_si_originalul_merge(self):
        self.patch(vault, '_gaseste_soffice', lambda: None)
        j = self.url_pdf()
        self.assertEqual((j['converted'], j['conversion_available']), (True, False))
        r = self.get(j['url'], token=None)
        self.assertEqual((r.status_code, r.get_json()['code']), (501, 'conversie_indisponibila'))
        self.assertIn('nu e instalata', r.get_json()['error'])
        r = self.get(j['original_url'], token=None)
        self.assertEqual((r.status_code, r.data), (200, DOCX))
        self.assertFalse(os.path.exists(self.cache), 'nimic nu s-a scris')

    def test_conversie_esuata_timeout_si_pdf_gol(self):
        for kw, status, cod in (({'cod': 1}, 502, 'conversie_esuata'), ({'scrie_pdf': False}, 502, 'conversie_esuata'),
                                ({'urma': subprocess.TimeoutExpired('soffice', 60)}, 504, 'conversie_timeout'),
                                ({'urma': OSError('nu porneste')}, 502, 'conversie_nu_porneste')):
            with self.subTest(kw=kw):
                if os.path.isdir(self.cache):                                # alt esec pentru acelasi continut: fara marcajul celui dinainte
                    [os.remove(os.path.join(self.cache, n)) for n in os.listdir(self.cache) if n.endswith('.fail')]
                fals, _ = soffice_fals(**kw)
                self.conversie(fals)
                r = self.get(self.url_pdf()['url'], token=None)
                self.assertEqual((r.status_code, r.get_json()['code']), (status, cod))
                self.assertEqual([n for n in os.listdir(self.cache) if n.endswith('.pdf')], [], 'niciun PDF pe jumatate in cache')
                self.assertEqual([n for n in os.listdir(self.cache) if n.startswith('.conv-')], [])
        # dupa un esec, blocarea e libera: urmatoarea conversie reuseste
        fals, stare = soffice_fals()
        self.conversie(fals)
        self.assertEqual(self.get(self.url_pdf()['url'], token=None).status_code, 200)

    def test_esecul_se_tine_minte_5_minute_si_nu_relanseaza_soffice(self):
        fals, stare = soffice_fals(cod=1)
        self.conversie(fals)
        url = self.url_pdf()['url']
        r = self.get(url, token=None)
        self.assertEqual((r.status_code, r.get_json()['code']), (502, 'conversie_esuata'))
        self.assertEqual(len(stare['apeluri']), 2, 'exportul direct si .odt-ul (RUTA_ODF), ambele cu codul 1')
        marcaje = [n for n in os.listdir(self.cache) if n.endswith('.fail')]
        self.assertEqual(len(marcaje), 1)
        for _ in range(3):
            r = self.get(url, token=None)
            self.assertEqual((r.status_code, r.get_json()['code']), (502, 'conversie_esuata'))
        self.assertEqual(len(stare['apeluri']), 2, 'marcajul proaspat: nici soffice, nici lock')
        # alt continut: alt hash, alt rezultat
        scrie(self.insync, 'clienti/bun.docx', DOCX + b'bun')
        ok, stare2 = soffice_fals()
        self.conversie(ok)
        self.assertEqual(self.get(self.url_pdf('raw/clienti/bun.docx')['url'], token=None).status_code, 200)
        self.assertEqual(len(stare2['apeluri']), 1)
        # dupa TTL se incearca din nou
        cale = os.path.join(self.cache, marcaje[0])
        vechi = time.time() - vault.TTL_ESEC_S - 5
        os.utime(cale, (vechi, vechi))
        self.conversie(ok)
        self.assertEqual(self.get(url, token=None).status_code, 200)
        self.assertEqual(len(stare2['apeluri']), 2)

    def test_ocupat_501_si_soffice_care_nu_porneste_nu_lasa_marcaj(self):
        fals, _ = soffice_fals(urma=OSError('nu porneste'))
        self.conversie(fals)
        self.assertEqual(self.get(self.url_pdf()['url'], token=None).status_code, 502)
        self.assertEqual([n for n in os.listdir(self.cache) if n.endswith('.fail')], [])
        self.patch(vault, '_gaseste_soffice', lambda: None)
        self.assertEqual(self.get(self.url_pdf()['url'], token=None).status_code, 501)
        self.assertEqual([n for n in os.listdir(self.cache) if n.endswith('.fail')], [])

    def test_marcajele_expirate_se_curata(self):
        os.makedirs(self.cache)
        vechi, nou = os.path.join(self.cache, 'a-docx.fail'), os.path.join(self.cache, 'b-docx.fail')
        for c in (vechi, nou):
            open(c, 'w').close()
        t = time.time() - vault.TTL_ESEC_S - 5
        os.utime(vechi, (t, t))
        vault._taie_cache()
        self.assertEqual((os.path.exists(vechi), os.path.exists(nou)), (False, True))

    def test_fisier_rescris_intre_hash_si_copiere_nu_otraveste_cache_ul(self):
        import hashlib
        fals, stare = soffice_fals()
        self.conversie(fals)
        vechi_cont, nou_cont = DOCX, DOCX + b'rescris'
        cale = os.path.join(self.insync, 'clienti', 'plan.docx')
        copiaza_real = vault.shutil.copyfile

        def rescrie_apoi_copiaza(sursa, dest, *a, **k):
            if sursa == os.path.realpath(cale):
                with open(cale, 'wb') as fh:                         # git reset --hard intre sha256 si copiere
                    fh.write(nou_cont)
            return copiaza_real(sursa, dest, *a, **k)
        self.patch(vault.shutil, 'copyfile', rescrie_apoi_copiaza)
        j = self.url_pdf()
        self.assertEqual(self.get(j['url'], token=None).status_code, 200)
        sha_vechi, sha_nou = (hashlib.sha256(c).hexdigest() for c in (vechi_cont, nou_cont))
        pdfuri = sorted(n for n in os.listdir(self.cache) if n.endswith('.pdf'))
        self.assertEqual(pdfuri, [vault._nume_cache(sha_nou, 'docx')], 'doar sub hash-ul continutului convertit, nu al celui vechi')
        self.assertNotIn(sha_vechi, ' '.join(os.listdir(self.cache)))
        with open(os.path.join(self.cache, pdfuri[0]), 'rb') as fh:
            self.assertTrue(fh.read().startswith(b'%PDF-'))
        self.assertTrue(stare['apeluri'][0]['cmd'][-1].endswith('in.docx'))

    def test_sursa_prea_mare_si_varianta_pe_non_office(self):
        fals, stare = soffice_fals()
        self.conversie(fals)
        self.patch(vault, 'MAX_SURSA_CONVERSIE', 10)
        r = self.get(self.url_pdf()['url'], token=None)
        self.assertEqual((r.status_code, r.get_json()['code']), (413, 'prea_mare'))
        self.assertEqual(stare['apeluri'], [])

    def test_dispozitivul_nu_converteste_ce_nu_poate_citi(self):
        fals, stare = soffice_fals()
        self.conversie(fals)
        self.assertEqual(self.link('raw/clienti/plan.docx', token=DEVICE).status_code, 403)
        self.assertEqual(self.get('/vault-file/raw/clienti/plan.docx', token=DEVICE, query_string={'f': 'pdf'}).status_code, 403)
        self.assertEqual(stare['apeluri'], [])
        j = self.url_pdf('wiki/job/raport.docx', token=DEVICE)
        self.assertEqual(self.get(j['url'], token=None).status_code, 200)

    def test_constructorul_comenzii(self):
        uri = 'file:///c/lo-profil'
        gol = vault._comanda_soffice('/u/soffice', uri, '/o', '/o/in.docx')
        self.assertEqual(gol, ['/u/soffice', '-env:UserInstallation=file:///c/lo-profil', '--headless', '--norestore', '--nolockcheck',
                               '--nologo', '--nodefault', '--convert-to', 'pdf', '--outdir', '/o', '/o/in.docx'])
        cu_timeout = vault._comanda_soffice('/u/soffice', uri, '/o', '/o/in.docx', timeout_bin='/u/timeout')
        self.assertEqual(cu_timeout[:3], ['/u/timeout', '60', '/u/soffice'])
        complet = vault._comanda_soffice('/u/soffice', uri, '/o', '/o/in.docx', '/u/systemd-run', '/u/timeout')
        self.assertEqual(complet[:11], ['/u/systemd-run', '--user', '--scope', '--quiet', '-p', 'MemoryMax=600M', '-p',
                                        'MemorySwapMax=0', '/u/timeout', '60', '/u/soffice'])
        self.assertEqual(complet[11:], gol[1:])

    def test_runtime_dir_ajunge_in_mediul_procesului_si_nu_scurge_secrete(self):
        self.patch(vault, '_runtime_dir', lambda: '/run/user/1000')
        self.patch(vault, '_ambalaj_disponibil', lambda: ('/usr/bin/systemd-run', '/usr/bin/timeout'))
        fals, stare = soffice_fals()
        self.conversie(fals)
        self.assertEqual(self.get(self.url_pdf()['url'], token=None).status_code, 200)
        ap = stare['apeluri'][0]
        self.assertEqual(ap['env']['XDG_RUNTIME_DIR'], '/run/user/1000')
        self.assertEqual(ap['cmd'][:3], ['/usr/bin/systemd-run', '--user', '--scope'])
        self.assertIn('MemoryMax=600M', ap['cmd'])

    def test_fara_bus_systemd_reia_direct_si_timeout_124_e_504(self):
        self.patch(vault, '_ambalaj_disponibil', lambda: ('/usr/bin/systemd-run', '/usr/bin/timeout'))
        apeluri = []

        def fals(cmd, cwd, env, timeout):
            apeluri.append(cmd)
            if cmd[0].endswith('systemd-run'):
                return 1, 'Failed to connect to bus: No medium found'
            with open(os.path.join(cmd[cmd.index('--outdir') + 1], 'in.pdf'), 'wb') as fh:
                fh.write(b'%PDF-1.7 direct')
            return 0, ''
        self.conversie(fals)
        self.assertEqual(self.get(self.url_pdf()['url'], token=None).status_code, 200)
        self.assertEqual([c[0] for c in apeluri], ['/usr/bin/systemd-run', '/usr/bin/timeout'])
        self.conversie(lambda cmd, cwd, env, timeout: (124, ''))
        scrie(self.insync, 'clienti/lent.docx', DOCX + b'lent')
        r = self.get(self.url_pdf('raw/clienti/lent.docx')['url'], token=None)
        self.assertEqual((r.status_code, r.get_json()['code']), (504, 'conversie_timeout'))

    @unittest.skipUnless(os.name == 'posix', 'script shell')
    def test_cu_un_executabil_real_si_timeout_care_omoara_procesul(self):
        director = self.dir_temp()
        pid_fisier = os.path.join(director, 'pid')
        self.script = os.path.join(director, 'soffice')
        with open(self.script, 'w') as fh:
            fh.write('#!/bin/sh\n'
                     'while [ "$1" != "--outdir" ]; do shift; done\n'
                     'out="$2"; in="$3"\n'
                     'if [ -f "$out/../../dormi" ]; then echo $$ > "%s"; sleep 30; fi\n'
                     'printf "%%%%PDF-1.4 real" > "$out/in.pdf"\n' % pid_fisier)
        os.chmod(self.script, os.stat(self.script).st_mode | stat.S_IEXEC)
        self.patch(vault, '_gaseste_soffice', lambda: self.script)
        self.patch(vault, 'MARJA_TIMEOUT', 0)
        self.assertEqual(self.get(self.url_pdf()['url'], token=None).data, b'%PDF-1.4 real')
        # al doilea: scriptul doarme; timeout-ul de 1 s il omoara
        self.patch(vault, 'TIMEOUT_CONVERSIE', 1)
        with open(os.path.join(os.path.dirname(self.cache), 'dormi'), 'w'):
            pass
        scrie(self.insync, 'clienti/altul.docx', DOCX + b'x')
        t0 = time.time()
        r = self.get(self.url_pdf('raw/clienti/altul.docx')['url'], token=None)
        self.assertEqual((r.status_code, r.get_json()['code']), (504, 'conversie_timeout'))
        self.assertLess(time.time() - t0, 10)
        with open(pid_fisier) as fh:
            pid = int(fh.read())
        time.sleep(0.3)
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)


class Atasamente(CuOglinda):

    def setUp(self):
        super().setUp()
        self.dir_as = os.path.join(self.dir_temp(), 'asistent')
        self.patch(asistent, 'DIR_ASISTENT', self.dir_as)
        self.cache = os.path.join(self.dir_temp(), 'vault-cache')
        self.patch(vault, 'DIR_CACHE', self.cache)

    def urca(self, octeti, nume, tip):
        r = self.client.post('/api/asistent/atasamente', headers=self.bearer(FULL), content_type='multipart/form-data',
                             data={'fisier': (io.BytesIO(octeti), nume, tip)})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['id']

    def link_as(self, id_, token=DEVICE):
        return self.get('/api/vault/link', token=token, query_string={'src': 'asistent', 'id': id_})

    def test_pdf_din_fir_prin_link_semnat(self):
        id_ = self.urca(PDF, 'Manual client.pdf', 'application/pdf')
        r = self.link_as(id_)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        j = r.get_json()
        self.assertEqual((j['src'], j['name'], j['converted']), ('asistent', 'Manual client.pdf', False))
        self.assertIn('src=asistent', j['url'])
        self.assertRegex(j['url'], r'^/vault-file/a_[0-9a-f]{12}\?')
        r = self.get(j['url'], token=None, headers={'Range': 'bytes=0-99'})
        self.assertEqual((r.status_code, r.data), (206, PDF[:100]))

    def test_accesul_ca_la_atasamentele_de_azi(self):
        id_ = self.urca(PDF, 'm.pdf', 'application/pdf')
        cale = '/vault-file/%s' % id_
        self.assertEqual(self.get(cale, token=None, query_string={'src': 'asistent'}).status_code, 401)
        for token in (DEVICE, FULL):
            self.assertEqual(self.get(cale, token=token, query_string={'src': 'asistent'}).status_code, 200)
        self.assertEqual(self.link_as(id_, token=None).status_code, 401)
        # fara `src` e calea unui fisier din vault, nu un atasament
        self.assertEqual(self.get(cale, token=FULL).status_code, 404)

    def test_id_necunoscut_sau_cu_forma_gresita(self):
        for id_ in ('a_000000000000', 'a_zz', '../x', 'a_0123456789abc', ''):
            with self.subTest(id_=id_):
                r = self.link_as(id_, token=FULL)
                self.assertIn(r.status_code, (400, 404))
        r = self.get('/vault-file/a_000000000000', token=FULL, query_string={'src': 'asistent'})
        self.assertEqual((r.status_code, r.get_json()['code']), (404, 'nu_exista'))
        self.assertEqual(self.get('/vault-file/..%2Fa_000000000000', token=FULL, query_string={'src': 'asistent'}).status_code, 404)

    def test_docx_din_fir_se_converteste_si_originalul_e_atasament(self):
        id_ = self.urca(DOCX, 'Raport.docx', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')
        fals, stare = soffice_fals()
        self.patch(vault, '_executa_soffice', fals)
        self.patch(vault, '_gaseste_soffice', lambda: '/usr/bin/soffice-fals')
        j = self.link_as(id_).get_json()
        self.assertTrue(j['converted'])
        r = self.get(j['url'], token=None)
        self.assertEqual((r.status_code, r.headers['Content-Type']), (200, 'application/pdf'))
        r = self.get(j['original_url'], token=None)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.headers['Content-Disposition'].startswith('attachment'))
        self.assertEqual(len(stare['apeluri']), 1)

    def test_o_poza_din_fir_si_un_text_nu_se_converteste(self):
        id_ = self.urca(b'# Titlu\ntext\n', 'nota.md', 'text/markdown')
        j = self.link_as(id_).get_json()
        self.assertFalse(j['converted'])
        r = self.get(j['url'], token=None)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.get(j['url'] + '&f=pdf', token=None).status_code, 403, 'varianta schimbata invalideaza semnatura')
        self.assertEqual(self.get('/vault-file/%s' % id_, token=FULL, query_string={'src': 'asistent', 'f': 'pdf'}).status_code, 400)

    def test_atasamentul_nu_se_da_cu_o_semnatura_de_vault(self):
        id_ = self.urca(PDF, 'm.pdf', 'application/pdf')
        exp = int(time.time()) + 600
        with self.app_module.app.app_context():
            s = vault._semneaza('f', 'vault', '', exp, id_)
        self.assertEqual(self.get('/vault-file/' + id_, token=None, query_string={'e': exp, 's': s, 'src': 'asistent'}).status_code, 403)


if __name__ == '__main__':
    unittest.main()
