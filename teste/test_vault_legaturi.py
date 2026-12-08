"""`GET /api/vault/backlinks` (`blueprints/vault.py`) si regulile de legaturi din `blueprints/vault_legaturi.py`.

Pazite aici, toate tacute daca se strica:
  - ce spune ruta: notele care leaga spre o nota prin `[x](cale.md#ancora)` (relativ sau de la radacina) si `[[nota]]` / `[[nota|text]]`,
    unice, dupa cale, cel mult 50, fara nota insasi, fara legaturi din cod si fara legaturi externe;
  - rezolvarea `[[...]]` e portul celei din Torqa (`findPifVaultNote`): cale, apoi nume (cea mai apropiata), apoi titlu;
  - 400 (cale lipsa, iesita din vault, nu e .md), 404, 401 fara token; dispozitivul nu primeste ca sursa o nota exclusa si primeste 403 pe una
    exclusa ca tinta, inainte de 404;
  - indexul se reface cand se schimba HEAD si recitește doar notele schimbate.
Toate numele din fixtura sunt inventate. `git` e real (un depozit de proba intr-un director temporar).
"""

import os
import time
import unittest
from unittest import mock

from _aplicatia import CuAplicatia, DEVICE, FULL
from _baza import Test
from test_vault_cititor import git, reseteaza_lista, scrie

from blueprints import vault
from blueprints.vault_legaturi import Rezolvator, extrage, rezolva_href

README = 'wiki/job/projects/acme/retrofit/README.md'
RUTA = '/api/vault/backlinks'

NOTE = {
    README: '---\ntitle: nu conteaza\n---\n# Retrofit Acme\n\n[eu](README.md) si [[README]] sunt autolegaturi.\n',
    'wiki/job/projects/_index.md': '# Proiecte\n\n- [Retrofit](acme/retrofit/README.md)\n',
    'wiki/job/projects/acme/retrofit/jurnal.md': '# Jurnal\n\nVezi [scopul](README.md#scop) si [din nou](./README.md).\n',
    'wiki/job/teorie/de-la-radacina.md': '# De la radacina\n\n[x](/wiki/job/projects/acme/retrofit/README.md?v=1#a)\n',
    'wiki/job/teorie/relativ-sus.md': 'fara heading\n\n[x](../projects/acme/retrofit/README.md)\n',
    'wiki/job/teorie/wiki-cale.md': '# Wiki cale\n\n[[acme/retrofit/README]] si ![[projects/acme/retrofit/README#scop]]\n',
    'wiki/job/teorie/wiki-alias.md': '# Wiki alias\n\n[[Retrofit Acme|montajul nou]]\n',
    'wiki/job/teorie/cu-spatii.md': '# Cu spatii\n\n[x](../projects/acme/retrofit/README%2Emd) [y](<../Alta nota.md>)\n',
    'wiki/job/Alta nota.md': '# Alta nota\n',
    'wiki/job/teorie/in-cod.md': ('# In cod\n\n```md\n[x](../projects/acme/retrofit/README.md)\n[[Retrofit Acme]]\n```\n\n'
                                  'si inline `[[Retrofit Acme]]` si ``[x](../projects/acme/retrofit/README.md)``.\n'),
    'wiki/job/teorie/extern.md': ('# Extern\n\n[a](https://example.com/wiki/job/projects/acme/retrofit/README.md) [b](#README) '
                                  '[c](mailto:x@example.com) [[manual.pdf]] [d](../projects/acme/retrofit/README.txt)\n'),
    'wiki/job/teorie/alta-tinta.md': '# Alta tinta\n\n[x](../projects/_index.md) [[Nu Exista]]\n',
    'wiki/personal/privat.md': '# Privat\n\nlegatura spre [Retrofit](../job/projects/acme/retrofit/README.md) si [[Retrofit Acme]]\n',
    'wiki/personal/alta.md': '# Alta personala\n',
    'wiki/job/teorie/spre-privat.md': '# Spre privat\n\n[x](../../personal/alta.md)\n',
    'references/vault-exclude.txt': 'wiki/personal/\n',
    'wiki/job/note.txt': 'nu e nota: [x](projects/acme/retrofit/README.md)\n',
}


def vault_mic(radacina, note=None):
    oglinda = os.path.join(radacina, 'oglinda')
    os.makedirs(oglinda)
    note = NOTE if note is None else note
    for rel, c in note.items():
        scrie(oglinda, rel, c)
    git(oglinda, 'init', '-q')
    git(oglinda, 'add', '--', *note)
    git(oglinda, 'commit', '-q', '-m', 'proba')
    return oglinda


def comite(oglinda, mesaj, *cai):
    git(oglinda, 'add', '--', *cai)
    git(oglinda, 'commit', '-q', '-m', mesaj)


def reseteaza():
    reseteaza_lista()
    vault._tree_cache.update(vault=None, commit=None, notes=None, files=None)
    vault._leg_cache.update(vault=None, parsate={}, inverse={})


# =============================================================== functii pure

class Extragere(Test):

    def test_legaturi_markdown_si_wiki(self):
        hrefuri, tinte = extrage('[a](x.md) ![b](img.png) [c](<y z.md#h> "titlu") [d]( z.md ) [[N]] [[M|text]] ![[P#sectiune]] [[N]]\n'
                                 '[ref]: ref.md\n')
        self.assertEqual(hrefuri, ('x.md', 'img.png', 'y z.md#h', 'z.md', 'ref.md'))
        self.assertEqual(tinte, ('N', 'M', 'P#sectiune'), 'fara duplicate, fara text')

    def test_ce_nu_e_legatura_interna(self):
        hrefuri, tinte = extrage('[a](https://a.example/x.md) [b](#ancora) [c](mailto:u@example.com) [d](//cdn.example/x.md) [[doc.pdf]] '
                                 '[[Poza.PNG|x]] [e]()\n')
        self.assertEqual((hrefuri, tinte), ((), ()))

    def test_codul_nu_leaga(self):
        text = '```\n[a](a.md)\n```\n~~~py\n[[B]]\n~~~~\nlinie `[[C]]` si ``[d](d.md)``\n```\n[[F]] gard nesfarsit\n'
        self.assertEqual(extrage(text), ((), ()))
        self.assertEqual(extrage('```\n[a](a.md)\n```x\n[b](b.md)\n```\n[c](c.md)\n'), (('c.md',), ()),
                         'un gard se inchide doar cu un gard curat, la fel de lung')

    def test_text_fara_legaturi_nu_se_parseaza(self):
        self.assertEqual(extrage('doar text, `cod` si [paranteze] (separate)\n'), ((), ()))


class RezolvareHref(Test):

    def test_cazuri(self):
        baza = 'wiki/job/siemens/g120.md'
        for href, asteptat in (
                ('field-notes.md', 'wiki/job/siemens/field-notes.md'),
                ('./a/../b.md', 'wiki/job/siemens/b.md'),
                ('../../../raw/x.pdf#page=32', 'raw/x.pdf'),
                ('/wiki/job/x.md', 'wiki/job/x.md'),
                ('Alta%20nota.md#h', 'wiki/job/siemens/Alta nota.md'),
                ('a.md?x=1', 'wiki/job/siemens/a.md'),
                ('%E0%A4%A.md', 'wiki/job/siemens/%E0%A4%A.md'),          # decodare invalida: ramane ca atare
                ('../../../../x.md', None), ('../../../../../x.md', None), ('#h', None), ('', None), ('/', None)):
            with self.subTest(href=href):
                self.assertEqual(rezolva_href(baza, href), asteptat)


class RezolvareWiki(Test):
    NOTE = [{'path': p, 'title': t} for p, t in (
        ('wiki/job/a/dup.md', 'Dup A'), ('wiki/job/b/c/dup.md', 'Dup C'), ('wiki/job/b/dup.md', 'Dup B'), ('wiki/job/unic.md', 'Un titlu'),
        ('notes/Mare.md', 'mare'), ('wiki/job/x/Segment.md', 'Alt Titlu'))]

    def rez(self, tinta, de_la=''):
        return Rezolvator(self.NOTE).rezolva(tinta, de_la)

    def test_cale_intreaga_apoi_nume_apoi_titlu(self):
        self.assertEqual(self.rez('wiki/job/unic'), 'wiki/job/unic.md')
        self.assertEqual(self.rez('Wiki/Job/Unic.md'), 'wiki/job/unic.md', 'fara majuscule, cu sau fara .md')
        self.assertEqual(self.rez('unic'), 'wiki/job/unic.md', 'numele de fisier')
        self.assertEqual(self.rez('b/c/dup'), 'wiki/job/b/c/dup.md', 'sufix de cale')
        self.assertEqual(self.rez('un titlu'), 'wiki/job/unic.md', 'titlul')
        self.assertEqual(self.rez('mare#sectiune'), 'notes/Mare.md')
        self.assertEqual(self.rez('mare^bloc'), 'notes/Mare.md')
        self.assertEqual(self.rez('ent'), None, 'un sufix de text nu e un sufix de cale')
        self.assertEqual(self.rez('x\\segment'), 'wiki/job/x/Segment.md', 'backslash = slash')
        for gol in ('', '#sectiune', '   ', 'nu-exista'):
            self.assertIsNone(self.rez(gol), repr(gol))

    def test_la_nume_comun_cea_mai_apropiata_apoi_cea_mai_scurta(self):
        self.assertEqual(self.rez('dup', 'wiki/job/b/c/x.md'), 'wiki/job/b/c/dup.md')
        self.assertEqual(self.rez('dup', 'wiki/job/a/x.md'), 'wiki/job/a/dup.md')
        self.assertEqual(self.rez('dup', 'wiki/job/b/x.md'), 'wiki/job/b/dup.md', 'doi la aceeasi distanta in b/: cea scurta')
        self.assertEqual(self.rez('dup', 'notes/x.md'), 'wiki/job/a/dup.md', 'nicio apropiere: cea mai scurta cale; la lungime egala, prima din arbore')
        self.assertEqual(self.rez('c/dup', 'wiki/job/a/x.md'), 'wiki/job/b/c/dup.md')


# =============================================================== ruta

class CuVault(CuAplicatia):

    def setUp(self):
        super().setUp()
        self.patch(self.app_module, 'RATE_LIMIT', 100000)
        self.radacina = self.dir_temp()
        self.vault = vault_mic(self.radacina)
        from utils import set_app_setting
        set_app_setting('obsidian_vault_path', self.vault)
        reseteaza()
        self.patch(vault, '_maybe_refresh_vault', mock.Mock())

    def get(self, path, token=FULL, **kw):
        h = self.bearer(token) if token else {}
        r = self.client.get(RUTA, headers=h, query_string={'path': path} if path is not None else None, **kw)
        r.get_data()
        r.close()
        return r

    def cai(self, path, token=FULL):
        r = self.get(path, token)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return [l['path'] for l in r.get_json()['links']]


class Ruta(CuVault):

    def test_exemplu_de_contract(self):
        r = self.get('wiki/job/projects/acme/retrofit/README.md')
        self.assertEqual(r.status_code, 200)
        corp = r.get_json()
        self.assertEqual(set(corp), {'path', 'links'})
        self.assertEqual(corp['path'], README)
        self.assertEqual(corp['links'][0], {'path': 'wiki/job/projects/_index.md', 'title': 'Proiecte'})
        self.assertEqual([l['path'] for l in corp['links']], [
            'wiki/job/projects/_index.md', 'wiki/job/projects/acme/retrofit/jurnal.md', 'wiki/job/teorie/cu-spatii.md',
            'wiki/job/teorie/de-la-radacina.md', 'wiki/job/teorie/relativ-sus.md', 'wiki/job/teorie/wiki-alias.md',
            'wiki/job/teorie/wiki-cale.md', 'wiki/personal/privat.md'])

    def test_fiecare_fel_de_legatura(self):
        cai = self.cai(README)
        for cale, fel in (('wiki/job/projects/_index.md', 'markdown relativ'),
                          ('wiki/job/projects/acme/retrofit/jurnal.md', 'cu #ancora si cu ./'),
                          ('wiki/job/teorie/de-la-radacina.md', 'de la radacina, cu ?si #'),
                          ('wiki/job/teorie/relativ-sus.md', 'cu ../'),
                          ('wiki/job/teorie/cu-spatii.md', 'cu %2E si <...>'),
                          ('wiki/job/teorie/wiki-cale.md', '[[cale]] si ![[cale#sectiune]]'),
                          ('wiki/job/teorie/wiki-alias.md', '[[titlu|alias]]')):
            self.assertIn(cale, cai, fel)

    def test_ce_nu_e_legatura_nu_intra(self):
        cai = self.cai(README)
        for cale, de_ce in ((README, 'autolegatura'), ('wiki/job/teorie/in-cod.md', 'doar in cod'),
                            ('wiki/job/teorie/extern.md', 'extern, ancora, alt fisier'),
                            ('wiki/job/teorie/alta-tinta.md', 'leaga spre alta nota'), ('wiki/job/note.txt', 'nu e nota')):
            self.assertNotIn(cale, cai, de_ce)

    def test_alta_nota_si_tinta_fara_legaturi(self):
        self.assertEqual(self.cai('wiki/job/projects/_index.md'), ['wiki/job/teorie/alta-tinta.md'])
        self.assertEqual(self.cai('wiki/job/Alta nota.md'), ['wiki/job/teorie/cu-spatii.md'])
        self.assertEqual(self.cai('wiki/job/teorie/in-cod.md'), [])

    def test_titlul_e_cel_din_arbore(self):
        titluri = {l['path']: l['title'] for l in self.get(README).get_json()['links']}
        self.assertEqual(titluri['wiki/job/teorie/relativ-sus.md'], 'relativ-sus', 'fara heading: numele fisierului')
        self.assertEqual(titluri['wiki/job/teorie/wiki-alias.md'], 'Wiki alias')
        arbore = {n['path']: n['title'] for n in self.client.get('/api/vault/tree', headers=self.bearer()).get_json()['notes']}
        for p, t in titluri.items():
            self.assertEqual(arbore[p], t)

    def test_forme_ale_caii_cerute(self):
        for forma in ('/' + README, README.replace('/', '\\'), 'wiki/job/./projects/acme/retrofit/README.md',
                      'wiki/job/teorie/../projects/acme/retrofit/README.md'):
            with self.subTest(forma=forma):
                r = self.get(forma)
                self.assertEqual((r.status_code, r.get_json()['path']), (200, README))

    def test_cel_mult_50_unice_sortate(self):
        for i in range(60):
            scrie(self.vault, 'wiki/job/multe/n%02d.md' % (59 - i), '# N\n[a](../projects/acme/retrofit/README.md) [b](../projects/acme/retrofit/README.md#x)\n')
        comite(self.vault, 'multe', 'wiki/job/multe')
        cai = self.cai(README)
        self.assertEqual(len(cai), 50)
        self.assertEqual(cai, sorted(cai))
        self.assertEqual(len(set(cai)), 50)
        self.assertEqual(cai[:2], ['wiki/job/multe/n00.md', 'wiki/job/multe/n01.md'])

    def test_cereri_gresite(self):
        for path, cod, de_ce in ((None, 'lipseste_path', 'fara path'), ('', 'lipseste_path', 'gol'), ('a' * 1100 + '.md', 'lipseste_path', 'prea lung'),
                                 ('wiki/\x00a.md', 'cale_invalida', 'NUL'), ('../afara.md', 'cale_invalida', 'iese din vault'),
                                 ('wiki/../../afara.md', 'cale_invalida', 'iese dupa normalizare'), ('..', 'cale_invalida', '..'),
                                 ('C:/x.md', 'cale_invalida', 'unitate'), ('wiki/job/note.txt', 'nu_e_nota', 'nu e .md'),
                                 ('wiki/job', 'nu_e_nota', 'folder')):
            with self.subTest(de_ce=de_ce):
                r = self.get(path)
                self.assertEqual((r.status_code, r.get_json()['code']), (400, cod))
                self.assertIn('error', r.get_json())

    def test_nota_inexistenta_da_404(self):
        for path in ('wiki/job/nu-exista.md', 'wiki/job/teorie/nu.md', 'wiki/job/projects.md'):
            r = self.get(path)
            self.assertEqual((r.status_code, r.get_json()['code']), (404, 'nu_exista'), path)

    def test_fara_token_401_si_nimic_nu_se_scurge(self):
        r = self.get(README, token=None)
        self.assertEqual(r.status_code, 401)
        self.assertNotIn('links', r.get_json())
        self.assertEqual(self.get(README, token='gresit').status_code, 401)

    def test_sesiunea_citeste_ca_masina(self):
        self.assertEqual(self.login().status_code, 200)
        r = self.client.get(RUTA, query_string={'path': README})
        self.assertEqual(r.status_code, 200)
        self.assertIn('wiki/personal/privat.md', [l['path'] for l in r.get_json()['links']])

    def test_o_singura_citire_pe_cerere_repetata(self):
        self.cai(README)
        with mock.patch.object(vault, '_citeste_legaturile', wraps=vault._citeste_legaturile) as citeste:
            self.assertEqual(self.get(README).status_code, 200)
            self.assertEqual(self.get('wiki/job/projects/_index.md').status_code, 200)
            self.assertEqual(citeste.call_count, 0, 'acelasi HEAD: indexul din cache')

    def test_nu_se_scrie_nimic(self):
        r = self.client.put(RUTA, headers=self.bearer(), json={'path': README})
        self.assertEqual(r.status_code, 405)


class Dispozitiv(CuVault):

    def test_sursa_exclusa_nu_apare_la_dispozitiv(self):
        self.assertIn('wiki/personal/privat.md', self.cai(README, FULL))
        cai = self.cai(README, DEVICE)
        self.assertNotIn('wiki/personal/privat.md', cai)
        self.assertEqual(cai, [c for c in self.cai(README, FULL) if c != 'wiki/personal/privat.md'])

    def test_tinta_exclusa_da_403_inainte_de_404(self):
        for path in ('wiki/personal/alta.md', 'wiki/personal/nu-exista.md', 'wiki/personal/../personal/alta.md'):
            r = self.get(path, DEVICE)
            self.assertEqual((r.status_code, r.get_json()['code']), (403, 'exclus'), path)
            self.assertNotIn('links', r.get_json())
        self.assertEqual(self.get('wiki/job/nu-exista.md', DEVICE).status_code, 404)
        self.assertEqual(self.cai('wiki/personal/alta.md', FULL), ['wiki/job/teorie/spre-privat.md'])
        self.assertEqual(self.get('tools/x.md', DEVICE).status_code, 403, 'minimul din cod')

    def test_rezolvarea_pe_note_vazute_de_dispozitiv(self):
        # `[[retrofit acme]]`: sesiunea o rezolva dupa NUME la nota exclusa (numele bate titlul); dispozitivul nu vede nota aceea, deci
        # o rezolva dupa titlu la README, exact ca aplicatia pe arborele lui.
        scrie(self.vault, 'wiki/personal/Retrofit Acme.md', '# Altceva\n')
        scrie(self.vault, 'wiki/job/alta/cu-titlu.md', '# Alt titlu\n[[retrofit acme]]\n')
        comite(self.vault, 'nota omonima', 'wiki/personal/Retrofit Acme.md', 'wiki/job/alta/cu-titlu.md')
        self.assertNotIn('wiki/job/alta/cu-titlu.md', self.cai(README, FULL))
        self.assertIn('wiki/job/alta/cu-titlu.md', self.cai('wiki/personal/Retrofit Acme.md', FULL))
        self.assertIn('wiki/job/alta/cu-titlu.md', self.cai(README, DEVICE))

    def test_lista_de_excluderi_noua_reface_indexul_dispozitivului(self):
        self.assertNotIn('wiki/personal/privat.md', self.cai(README, DEVICE))
        scrie(self.vault, 'references/vault-exclude.txt', '\n')
        comite(self.vault, 'fara excluderi', 'references/vault-exclude.txt')
        self.assertIn('wiki/personal/privat.md', self.cai(README, DEVICE))


class Reimprospatare(CuVault):

    def test_o_nota_schimbata_si_comisa_apare_si_dispare(self):
        scrie(self.vault, 'wiki/job/noua.md', '# Noua\n[x](projects/acme/retrofit/README.md)\n')
        comite(self.vault, 'nota noua', 'wiki/job/noua.md')
        self.assertIn('wiki/job/noua.md', self.cai(README))
        scrie(self.vault, 'wiki/job/noua.md', '# Noua\nfara legatura\n')
        time.sleep(0.01)
        comite(self.vault, 'fara legatura', 'wiki/job/noua.md')
        self.assertNotIn('wiki/job/noua.md', self.cai(README))

    def test_se_recitesc_doar_notele_schimbate(self):
        n = len([c for c in NOTE if c.endswith('.md') and not c.startswith('references/')])
        with mock.patch.object(vault, '_citeste_legaturile', wraps=vault._citeste_legaturile) as citeste:
            self.cai(README)
            self.assertEqual(citeste.call_count, n, 'prima constructie citeste toate notele')
            scrie(self.vault, 'wiki/job/teorie/relativ-sus.md', '# Relativ\nnu mai leaga\n')
            scrie(self.vault, 'wiki/job/proaspata.md', '# Proaspata\n[[Retrofit Acme]]\n')
            comite(self.vault, 'schimbari', 'wiki/job/teorie/relativ-sus.md', 'wiki/job/proaspata.md')
            citeste.reset_mock()
            cai = self.cai(README)
            self.assertEqual(citeste.call_count, 2, 'doar cea schimbata si cea noua')
        self.assertIn('wiki/job/proaspata.md', cai)
        self.assertNotIn('wiki/job/teorie/relativ-sus.md', cai)

    def test_o_nota_noua_schimba_rezolvarea_unei_legaturi_vechi(self):
        scrie(self.vault, 'wiki/job/proaspata.md', '# Proaspata\n[[tinta noua]]\n')
        comite(self.vault, 'sursa', 'wiki/job/proaspata.md')
        scrie(self.vault, 'wiki/job/tinta-noua.md', '# Tinta noua\n')
        self.assertEqual(self.cai('wiki/job/tinta-noua.md'), [], 'nota exista pe disc, dar nu e comisa: HEAD e acelasi')
        comite(self.vault, 'tinta', 'wiki/job/tinta-noua.md')
        self.assertEqual(self.cai('wiki/job/tinta-noua.md'), ['wiki/job/proaspata.md'],
                         'sursa nu s-a schimbat, dar tinta ei a aparut: legatura se rezolva acum')

    def test_o_nota_stearsa_iese_din_index(self):
        self.cai(README)
        git(self.vault, 'rm', '-q', '--', 'wiki/job/teorie/relativ-sus.md')
        git(self.vault, 'commit', '-q', '-m', 'sterge')
        self.assertNotIn('wiki/job/teorie/relativ-sus.md', self.cai(README))
        self.assertNotIn('wiki/job/teorie/relativ-sus.md', vault._leg_cache['parsate'])

    def test_alt_vault_goleste_cache_ul(self):
        self.cai(README)
        vault._leg_cache.update(vault='/alt/loc')
        self.assertIn('wiki/job/projects/_index.md', self.cai(README))


if __name__ == '__main__':
    unittest.main()
