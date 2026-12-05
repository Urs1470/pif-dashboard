"""Firul asistentului in SQLite (v49): ce nu se vede din contractul HTTP, dar tine serverul in picioare.

  - concurenta: fire si procese (gunicorn are 2 workeri x 16 fire) care scriu deodata nu pierd, nu dubleaza si nu incalca ordinea `rev`;
  - indexurile: interogarile fierbinti nu scaneaza tabela;
  - o scriere nu rescrie firul: atinge doar randurile schimbate;
  - baza inlocuita sub proces (db-upload) isi primeste tabela inapoi.
  - importul din fir.jsonl (de dinainte de v49) la pornire: o data, doar in tabela goala, cu copie `.bak`.
Contractul `/api/asistent` insusi e in `test_asistent.py`.
"""

import json
import os
import sqlite3
import stat
import subprocess
import sys
import threading
import unittest
import unittest.mock

from _aplicatia import DEVICE, FULL
from blueprints import asistent, asistent_fir
from test_asistent import Baza, REV0

RADACINA = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def rand(i, **camp):
    r = {'id': 'm_%06x' % i, 'ts': '2026-11-21T07:00:00Z', 'cine': 'asistent', 'tip': 'info', 'text': 'x %d' % i, 'stare': None}
    r.update(camp)
    return r


class Concurenta(Baza):

    def verifica(self, asteptate):
        randuri = self.randuri('fir.jsonl')
        self.assertEqual(len(randuri), asteptate)
        self.assertEqual(len({r['id'] for r in randuri}), asteptate, 'id-uri unice')
        revuri = [r['rev'] for r in randuri]
        self.assertEqual(revuri, sorted(set(revuri)), 'rev unic si crescator in ordinea firului')
        return randuri

    def test_fire_care_scriu_deodata_nu_pierd_nimic(self):
        erori, ok = [], []

        def scriitor(k):
            client = self.app_module.app.test_client()
            for j in range(15):
                r = client.post('/api/asistent/fir', json={'cine': 'asistent', 'tip': 'info', 'text': 'fir %d-%d' % (k, j)}, headers=self.h(FULL))
                (ok if r.status_code == 201 else erori).append(r.status_code)

        def cititor():
            client = self.app_module.app.test_client()
            while not oprit.is_set():
                r = client.get('/api/asistent', headers=self.h(DEVICE))
                if r.status_code != 200:
                    erori.append(r.status_code)
                else:
                    revuri = [m['rev'] for m in r.get_json()['fir']]
                    if revuri != sorted(revuri):
                        erori.append('fereastra necrescatoare')
        oprit = threading.Event()
        citi = [threading.Thread(target=cititor) for _ in range(2)]
        scriu = [threading.Thread(target=scriitor, args=(k,)) for k in range(8)]
        for t in citi + scriu:
            t.start()
        for t in scriu:
            t.join()
        oprit.set()
        for t in citi:
            t.join()
        self.assertEqual((erori, len(ok)), ([], 120))
        randuri = self.verifica(120)
        self.assertEqual(sorted(r['text'] for r in randuri), sorted('fir %d-%d' % (k, j) for k in range(8) for j in range(15)))

    def test_procese_care_scriu_deodata_nu_pierd_nimic(self):
        """Doi workeri gunicorn sunt doua procese, nu doua fire: doar SQLite le serializeaza."""
        script = (
            'import random, sys, time\n'
            'sys.path.insert(0, %r)\n'
            'from blueprints import asistent_fir\n'
            'for i in range(40):\n'
            '    with asistent_fir.scrie(int(time.time() * 1000)) as t:\n'
            '        id_ = t.id_nou(lambda: "m_%%06x" %% random.randrange(1 << 24))\n'
            '        t.adauga({"id": id_, "ts": "2026-11-29T08:00:00Z", "cine": "asistent", "tip": "info", "text": sys.argv[1] + "-" + str(i)})\n'
        ) % RADACINA
        env = dict(os.environ, PIF_DB_PATH=self.db)
        procese = [subprocess.Popen([sys.executable, '-c', script, 'p%d' % k], env=env, stderr=subprocess.PIPE) for k in range(3)]
        iesiri = []
        for p in procese:
            _, err = p.communicate(timeout=120)
            iesiri.append((p.returncode, err.decode()))
        self.assertEqual(iesiri, [(0, '')] * 3)
        randuri = self.verifica(120)
        self.assertEqual(sorted(r['text'] for r in randuri), sorted('p%d-%d' % (k, i) for k in range(3) for i in range(40)))

    def test_o_scriere_nu_blocheaza_citirile_si_nici_nu_e_blocata_de_ele(self):
        self.scrie_ion('unu')
        citire = sqlite3.connect(self.db)
        citire.execute('BEGIN')
        citire.execute('SELECT COUNT(*) FROM asistent_fir').fetchone()          # un cititor cu tranzactia deschisa (WAL)
        try:
            self.assertEqual(self.scrie_ion('doi').status_code, 201)
            self.assertEqual(citire.execute('SELECT COUNT(*) FROM asistent_fir').fetchone()[0], 1, 'cititorul isi pastreaza instantaneul')
        finally:
            citire.rollback()
            citire.close()
        self.assertEqual(len(self.randuri('fir.jsonl')), 2)

    def test_cursa_pe_aceeasi_conversatie_vocala_scrie_fiecare_rand_o_singura_data(self):
        rezultate = []

        def trimite():
            client = self.app_module.app.test_client()
            r = client.post('/api/asistent/fir/voce', headers=self.h(DEVICE),
                            json={'conversatie': 'conv1', 'randuri': [{'n': i, 'cine': 'ion' if i % 2 == 0 else 'torq', 'text': 'rand %d' % i} for i in range(10)]})
            rezultate.append((r.status_code, r.get_json()['adaugate']))
        fire = [threading.Thread(target=trimite) for _ in range(6)]
        for t in fire:
            t.start()
        for t in fire:
            t.join()
        self.assertEqual({s for s, _ in rezultate}, {201})
        self.assertEqual(sum(a for _, a in rezultate), 10, 'fiecare (conversatie, n) scris o singura data, oricate cereri se bat pe el')
        self.verifica(10)


class Indexuri(Baza):
    """Interogarile fierbinti ale firului: niciuna nu scaneaza tabela (`SCAN asistent_fir` fara index), la 500 de randuri ca pe server."""

    def setUp(self):
        super().setUp()
        self.scrie_randuri('fir.jsonl', [rand(i, rev=REV0 + i + 1, ts='2026-11-%02dT10:00:00Z' % (1 + i % 28), cine='ion' if i % 2 else 'asistent',
                                              stare='gata' if i % 3 else 'nou', **({'conversatie': 'c1', 'n': i} if i % 5 == 0 else {}))
                                         for i in range(500)])

    def plan(self, sql, *arg):
        with asistent_fir.citire() as conn:
            return [r[3] for r in conn.execute('EXPLAIN QUERY PLAN ' + sql, arg)]

    def test_nicio_citire_fierbinte_nu_scaneaza_tabela(self):
        interogari = {
            'max(rev)': ('SELECT COALESCE(MAX(rev), 0) FROM asistent_fir',),
            'dupa id': ('SELECT rand, rev FROM asistent_fir WHERE id = ?', 'm_000001'),
            'mesajele noi ale lui Ion': ("SELECT rand, rev FROM asistent_fir WHERE cine = 'ion' AND stare = 'nou' ORDER BY pos",),
            'mesajele din ultima ora': ("SELECT ts FROM asistent_fir WHERE cine = 'ion' AND conversatie IS NULL AND ts >= ?", '2026-11-10'),
            'randurile vocale din ultima ora': ('SELECT ts FROM asistent_fir WHERE conversatie IS NOT NULL AND ts >= ?', '2026-11-10'),
            'idempotenta vocala': ('SELECT 1 FROM asistent_fir WHERE conversatie = ? AND n = ? LIMIT 1', 'c1', 5),
            'randurile fara rev': ('SELECT pos FROM asistent_fir WHERE rev = 0 ORDER BY pos',),
            'candidatii la taiere': ("SELECT pos, id FROM asistent_fir WHERE pos < ? AND COALESCE(stare, '') NOT IN ('nou', 'preluat') "
                                     "AND deschisa = 0 ORDER BY pos", 400),
        }
        for nume, (sql, *arg) in interogari.items():
            with self.subTest(nume):
                plan = self.plan(sql, *arg)
                self.assertTrue(all('SCAN asistent_fir' not in p or 'USING' in p for p in plan), plan)
                self.assertTrue(any(('USING' in p or 'SEARCH' in p) for p in plan), plan)

    def test_fereastra_citeste_doar_ultimele_100_dupa_pozitie(self):
        with asistent_fir.citire() as conn:
            randuri = asistent_fir.fereastra(conn, 100)
            self.assertEqual([r['id'] for r in randuri], ['m_%06x' % i for i in range(400, 500)])
            self.assertEqual([r['id'] for r in asistent_fir.fereastra(conn, 100, dupa=REV0 + 497)], ['m_%06x' % i for i in range(497, 500)])
            plan = [r[3] for r in conn.execute('EXPLAIN QUERY PLAN SELECT rand, rev FROM (SELECT pos, rand, rev FROM asistent_fir '
                                               'ORDER BY pos DESC LIMIT ?) WHERE rev > ? ORDER BY pos', (100, 5))]
        self.assertNotIn('USE TEMP B-TREE FOR ORDER BY', plan[:2], 'interogarea interioara merge pe cheia de pozitie, fara sortare')


class UnaScriere(Baza):
    """O scriere atinge randurile schimbate, nu tot firul."""

    def test_schimbarea_unui_mesaj_scrie_un_singur_rand(self):
        for i in range(30):
            self.scrie_asistent(text='m %d' % i)
        id_ = self.scrie_asistent(tip='lucreaza', text='pas 1').get_json()['id']
        with asistent_fir.citire() as conn:
            inainte = {r['id']: r['rev'] for r in asistent_fir.toate(conn)}
        modificate = []
        connect = sqlite3.connect

        class Urmareste(sqlite3.Connection):
            def execute(self, sql, *a):
                if sql.lstrip().upper().startswith(('UPDATE', 'INSERT', 'DELETE')):
                    modificate.append(sql.lstrip().split(' SET')[0][:30])
                return super().execute(sql, *a)

            def executemany(self, sql, *a):
                if sql.lstrip().upper().startswith(('UPDATE', 'INSERT', 'DELETE')):
                    modificate.append(sql.lstrip().split(' SET')[0][:30])
                return super().executemany(sql, *a)
        with unittest.mock.patch.object(asistent_fir.database.sqlite3, 'connect', lambda *a, **k: connect(*a, factory=Urmareste, **k)):
            r = self.client.put('/api/asistent/fir/%s' % id_, json={'text': 'pas 2'}, headers=self.h(FULL))
        self.assertEqual(r.status_code, 200)
        with asistent_fir.citire() as conn:
            dupa = {r['id']: r['rev'] for r in asistent_fir.toate(conn)}
        self.assertEqual([i for i in dupa if dupa[i] != inainte[i]], [id_], 'doar mesajul editat are rev nou')
        self.assertEqual(modificate, ['UPDATE asistent_fir', 'UPDATE asistent_fir'], 'UPDATE-ul randului si stampila lui `rev`: nimic altceva')


class BazaInlocuita(Baza):

    def test_tabela_revine_dupa_ce_baza_e_inlocuita_sub_proces(self):
        """`/api/admin/db-upload` pune alt fisier de baza (alt inode) fara repornire: o baza de dinainte de v49 nu are tabela, iar firul
        nu trebuie sa dea 500 pana la urmatoarea pornire."""
        self.scrie_ion('inainte')
        veche = self.db + '.veche'
        c = sqlite3.connect(veche)
        c.execute('CREATE TABLE proiecte (id TEXT PRIMARY KEY)')
        c.commit()
        c.close()
        os.replace(veche, self.db)
        for sufix in ('-wal', '-shm'):
            if os.path.exists(self.db + sufix):
                os.remove(self.db + sufix)
        r = self.client.get('/api/asistent', headers=self.h(DEVICE))
        self.assertEqual((r.status_code, r.get_json()['fir']), (200, []))
        self.assertEqual(self.scrie_ion('dupa').status_code, 201)
        self.assertEqual([m['text'] for m in self.vedere()['fir']], ['dupa'])


class ImportFirVechi(Baza):
    """Pornirea cu un `fir.jsonl` de dinainte de v49: intra in tabela o singura data, fisierul ramane ca `.bak`."""

    def scrie_vechi(self, randuri, extra=b''):
        os.makedirs(self.dir, exist_ok=True)
        with open(os.path.join(self.dir, 'fir.jsonl'), 'wb') as fh:
            for r in randuri:
                fh.write((json.dumps(r, ensure_ascii=False) + '\n').encode('utf-8'))
            fh.write(extra)

    def vechi(self, n=5):
        """`n` randuri in formatul fir.jsonl scris de v1.9-v1.10: cu `rev` si `_h`."""
        return [rand(i, rev=REV0 + 10 * (i + 1), _h='abcdef012345', cine='ion' if i % 2 else 'asistent', stare='gata' if i % 2 else None,
                     ts='2026-11-21T07:%02d:00Z' % i) for i in range(n)]

    def test_firul_intra_in_tabela_in_ordine_cu_rev_si_fisierul_ramane_ca_bak(self):
        vechi = self.vechi()
        self.scrie_vechi(vechi)
        rezultat = asistent.importa_fir_vechi()
        self.assertEqual({k: rezultat[k] for k in ('importate', 'duplicate', 'ilizibile')}, {'importate': 5, 'duplicate': 0, 'ilizibile': 0})
        self.assertEqual(self.lista_dir(), ['fir.jsonl.bak'])
        self.assertEqual(os.path.basename(rezultat['copie']), 'fir.jsonl.bak')
        importat = self.randuri('fir.jsonl')
        # v1.14: importul trece prin `adauga`, deci fiecare rand primeste `loc` dupa reguli (Ion -> chat, `info` al asistentului -> activitate)
        locuri = ['activitate', 'chat', 'activitate', 'chat', 'activitate']
        self.assertEqual(importat, [dict({k: v for k, v in r.items() if k != '_h'}, loc=loc) for r, loc in zip(vechi, locuri)],
                         'aceleasi randuri, aceleasi rev, fara `_h`, plus `loc`')
        with open(os.path.join(self.dir, 'fir.jsonl.bak'), 'rb') as fh:
            self.assertEqual([json.loads(l) for l in fh.read().decode('utf-8').split('\n') if l], vechi, 'copia e fisierul vechi, neatins')
        self.assertEqual([m['id'] for m in self.vedere()['fir']], [r['id'] for r in vechi])

    def test_a_doua_pornire_nu_face_nimic(self):
        self.scrie_vechi(self.vechi())
        asistent.importa_fir_vechi()
        inainte = self.fisier('fir.jsonl')
        self.assertIsNone(asistent.importa_fir_vechi())
        self.assertEqual((self.fisier('fir.jsonl'), self.lista_dir()), (inainte, ['fir.jsonl.bak']))

    def test_fara_fisier_nu_face_nimic(self):
        self.assertIsNone(asistent.importa_fir_vechi())
        self.assertEqual(self.randuri('fir.jsonl'), [])

    def test_cu_tabela_plina_fisierul_ramane_pe_loc_si_se_logheaza(self):
        self.scrie_ion('exista deja')
        vechi = self.vechi()
        self.scrie_vechi(vechi)
        with self.assertLogs('pif_dashboard', 'WARNING') as jurnal:
            self.assertIsNone(asistent.importa_fir_vechi())
        self.assertTrue(any('nu se importa' in l for l in jurnal.output), jurnal.output)
        self.assertEqual([r['text'] for r in self.randuri('fir.jsonl')], ['exista deja'], 'tabela nu se atinge')
        self.assertEqual(self.lista_dir(), ['fir.jsonl'], 'fisierul nu se redenumeste')

    def test_liniile_ilizibile_merg_in_corupt_o_singura_data_si_restul_intra(self):
        vechi = self.vechi(3)
        self.scrie_vechi(vechi, extra=b'{"id": "m_zzzz\n\xff\xfe garbage\n[1]\n{"fara_id": 1}\n')
        rezultat = asistent.importa_fir_vechi()
        self.assertEqual((rezultat['importate'], rezultat['ilizibile']), (3, 4))
        with open(os.path.join(self.dir, 'fir.jsonl.corupt'), 'rb') as fh:
            corupt = fh.read()
        self.assertEqual(corupt.split(b'\n')[:-1], [b'{"id": "m_zzzz', b'\xff\xfe garbage', b'[1]', b'{"fara_id": 1}'])
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.dir, 'fir.jsonl.corupt')).st_mode), 0o600)
        self.assertEqual(len(self.randuri('fir.jsonl')), 3)
        self.assertEqual(self.lista_dir(), ['fir.jsonl.bak', 'fir.jsonl.corupt'])

    def test_randurile_fara_rev_primesc_rev_dupa_cele_cu_rev_in_ordinea_firului(self):
        randuri = [rand(0, rev=REV0 + 500), rand(1), rand(2, rev=REV0 + 600), rand(3)]
        self.scrie_vechi(randuri)
        asistent.importa_fir_vechi()
        revuri = [r['rev'] for r in self.randuri('fir.jsonl')]
        self.assertEqual(revuri[0], REV0 + 500)
        self.assertEqual(revuri[2], REV0 + 600)
        self.assertEqual(revuri[1], REV0 + 601, 'primul fara rev: dupa cel mai mare rev din fir, in ordinea firului')
        self.assertEqual(revuri[3], REV0 + 602)

    def test_id_duplicat_ramane_o_singura_data_prima_aparitie(self):
        self.scrie_vechi([rand(1, text='primul', rev=REV0 + 1), rand(2, rev=REV0 + 2), rand(1, text='al doilea', rev=REV0 + 3)])
        rezultat = asistent.importa_fir_vechi()
        self.assertEqual((rezultat['importate'], rezultat['duplicate']), (2, 1))
        self.assertEqual([r['text'] for r in self.randuri('fir.jsonl')], ['primul', 'x 2'])

    def test_un_bak_existent_nu_se_suprascrie(self):
        os.makedirs(self.dir, exist_ok=True)
        with open(os.path.join(self.dir, 'fir.jsonl.bak'), 'wb') as fh:
            fh.write(b'copia dinainte')
        self.scrie_vechi(self.vechi(2))
        rezultat = asistent.importa_fir_vechi()
        self.assertRegex(os.path.basename(rezultat['copie']), r'^fir\.jsonl\.bak\.\d{8}T\d{6}Z$')
        with open(os.path.join(self.dir, 'fir.jsonl.bak'), 'rb') as fh:
            self.assertEqual(fh.read(), b'copia dinainte')
        self.assertEqual(len(self.lista_dir()), 2)

    def test_un_fir_peste_plafon_se_importa_intreg(self):
        self.scrie_vechi([rand(i, rev=REV0 + i + 1) for i in range(520)])
        self.assertEqual(asistent.importa_fir_vechi()['importate'], 520)
        self.assertEqual(len(self.randuri('fir.jsonl')), 520, 'importul nu taie; plafonul se aplica la prima scriere')

    def test_detaliile_mesajelor_importate_raman_iar_orfanii_se_matura(self):
        self.scrie_vechi([rand(1, rev=REV0 + 1), rand(2, rev=REV0 + 2)])
        os.makedirs(os.path.join(self.dir, 'detalii'))
        for nume in ('m_000001.md', 'm_ffffff.md'):
            with open(os.path.join(self.dir, 'detalii', nume), 'w') as fh:
                fh.write('x')
        asistent.importa_fir_vechi()
        self.assertEqual(os.listdir(os.path.join(self.dir, 'detalii')), ['m_000001.md'])

    def test_doi_workeri_care_pornesc_deodata_importa_o_singura_data(self):
        self.scrie_vechi(self.vechi(50))
        bariera, rezultate = threading.Barrier(2), []

        def porneste():
            bariera.wait()
            rezultate.append(asistent.importa_fir_vechi())
        fire = [threading.Thread(target=porneste) for _ in range(2)]
        for t in fire:
            t.start()
        for t in fire:
            t.join()
        self.assertEqual(sorted(r is None for r in rezultate), [False, True])
        self.assertEqual(len(self.randuri('fir.jsonl')), 50)
        self.assertEqual(self.lista_dir(), ['fir.jsonl.bak'])

    def test_un_import_care_pica_lasa_fisierul_si_tabela_goala(self):
        self.scrie_vechi(self.vechi())
        with self.comit_pica(), self.assertRaises(sqlite3.OperationalError):
            asistent.importa_fir_vechi()
        self.assertEqual((self.lista_dir(), self.randuri('fir.jsonl')), (['fir.jsonl'], []))
        self.assertEqual(asistent.importa_fir_vechi()['importate'], 5, 'la urmatoarea pornire intra')

    def test_pornirea_aplicatiei_importa_o_data_si_un_import_picat_nu_o_opreste(self):
        mod = self.app_module
        self.patch(mod, '_startup_initialized', False)
        self.patch(mod, 'init_db', lambda: None)
        with unittest.mock.patch.object(mod, 'importa_fir_vechi', side_effect=RuntimeError('disc plin')) as importa:
            r = self.client.get('/api/asistent', headers=self.h(DEVICE))
            self.assertEqual(r.status_code, 200, 'un import picat nu opreste pornirea')
            self.client.get('/api/asistent', headers=self.h(DEVICE))
        self.assertEqual(importa.call_count, 1, 'o singura data pe proces')

    def test_exportul_si_importul_dau_acelasi_fir(self):
        """Intoarcerea la codul vechi (`mv fir.jsonl.bak` nu ajunge daca firul a crescut): exportul scrie fir.jsonl, iar importul il reia."""
        self.scrie_vechi(self.vechi(6))
        asistent.importa_fir_vechi()
        inainte = self.randuri('fir.jsonl')
        exportat = self.fisier('fir.jsonl')
        self.scrie_randuri('fir.jsonl', [])
        self.scrie_vechi([json.loads(l) for l in exportat.decode('utf-8').split('\n') if l])
        os.remove(os.path.join(self.dir, 'fir.jsonl.bak'))
        asistent.importa_fir_vechi()
        self.assertEqual(self.randuri('fir.jsonl'), inainte)


class Exportul(Baza):
    """Calea de intoarcere: tabela -> fir.jsonl, in formatul pe care il citea codul de dinaintea v49."""

    def test_exportul_pastreaza_randurile_si_rev_si_pune_amprenta_pe_coada(self):
        self.scrie_ion('unu')
        self.scrie_asistent(tip='raspuns', text='doi', pasi=[{'unealta': 'x', 'eticheta': 'y'}])
        octeti = self.fisier('fir.jsonl')
        randuri = [json.loads(l) for l in octeti.decode('utf-8').split('\n') if l]
        self.assertEqual([r['text'] for r in randuri], ['unu', 'doi'])
        self.assertEqual([r['rev'] for r in randuri], [REV0 + 1, REV0 + 2])
        self.assertTrue(all(r['_h'] == asistent_fir.amprenta(r) for r in randuri))
        self.assertEqual(randuri[1]['pasi'], [{'unealta': 'x', 'eticheta': 'y'}])


    def test_scriptul_exporta_atomic_cu_drepturi_600_si_nu_suprascrie_fara_forta(self):
        import fir_jsonl
        self.scrie_ion('unu')
        self.scrie_asistent(tip='raspuns', text='doi')
        out = os.path.join(self.dir, 'iesire', 'fir.jsonl')
        self.assertEqual(fir_jsonl.export(self.db, out), 2)
        with open(out, 'rb') as fh:
            self.assertEqual(fh.read(), self.fisier('fir.jsonl'))
        self.assertEqual(stat.S_IMODE(os.stat(out).st_mode), 0o600)
        self.assertEqual(os.listdir(os.path.dirname(out)), ['fir.jsonl'], 'niciun .tmp ramas')
        with self.assertRaises(SystemExit):
            fir_jsonl.export(self.db, out)
        self.scrie_ion('trei')
        self.assertEqual(fir_jsonl.export(self.db, out, forta=True), 3)

    def test_scriptul_nu_scrie_in_baza_si_refuza_o_baza_fara_tabela_sau_lipsa(self):
        import fir_jsonl
        self.scrie_ion('unu')
        inainte = self.fisier('fir.jsonl')
        out = os.path.join(self.dir, 'fir.jsonl')
        fir_jsonl.export(self.db, out)
        self.assertEqual(self.fisier('fir.jsonl'), inainte)
        goala = os.path.join(self.dir, 'goala.db')
        sqlite3.connect(goala).close()
        for db in (goala, os.path.join(self.dir, 'nu-exista.db')):
            with self.subTest(db=os.path.basename(db)), self.assertRaises(SystemExit):
                fir_jsonl.export(db, out + '.2')
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'nu-exista.db')), 'nu creeaza baza')

    def test_status_si_linia_de_comanda(self):
        import contextlib
        import io
        import fir_jsonl
        self.assertEqual(fir_jsonl.status(self.db), (0, 0))
        self.scrie_ion('unu')
        self.assertEqual(fir_jsonl.status(self.db), (1, REV0 + 1))
        out = os.path.join(self.dir, 'fir.jsonl')
        tipar = io.StringIO()
        with contextlib.redirect_stdout(tipar):
            self.assertEqual(fir_jsonl.main(['export', '--db', self.db, '--out', out]), 0)
            self.assertEqual(fir_jsonl.main(['status', '--db', self.db]), 0)
        self.assertIn('1 mesaje exportate', tipar.getvalue())
        self.assertIn('1 mesaje, rev maxim %d' % (REV0 + 1), tipar.getvalue())


if __name__ == '__main__':
    unittest.main()
