"""`loc` pe mesajele firului asistentului (contractul `/api/asistent` v1.14, decizia 2026-12-05 „Da, chat unic”).

  - regulile: fiecare din cele 9, cu cate un caz (si cazurile de margine ale regulilor 4 si 5);
  - `loc` explicit in corpul asistentului (bate regulile; valoare gresita = 400, nimic scris) si mesajul lui Ion, mereu `chat`;
  - editarile si schimbarile de stare nu schimba `loc` (mesajele scrise de server: `test_calculator.py`, `loc` pe linia de predare si intrebarea de
    expirare);
  - completarea randurilor vechi la migrarea v49 -> v50 (in ordinea firului, idempotenta, un rand cu `loc` nu se atinge);
  - plafonul pe fiecare `loc` (chat 500, restul 300) cu protectiile lui;
  - push-ul: doar la cerere (`push` in corp), la fel pe orice `loc`;
  - `GET /api/asistent?loc=` si capabilitatea `loc`.
Contractul general al firului e in `test_asistent.py`; magazia, in `test_asistent_fir.py`.
"""

import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from unittest import mock

from _aplicatia import DEVICE, FULL
from blueprints import asistent, asistent_fir, asistent_loc, fcm
from test_asistent import Baza, OPTIUNI, REV0
from _baza import CuBazaNoua
from test_migrari import MigrareaV44, MigrareaV46

LOCURI = ('chat', 'lucru', 'activitate', 'sistem', 'idei', 'stiri')


class Loc(Baza):
    """Ajutoare: scrie un mesaj si intoarce `(id, loc)`."""

    def mesaj(self, **camp):
        r = self.scrie_asistent(**camp)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['id']

    def loc_mesaj(self, id_):
        return next(m for m in self.vedere()['fir'] if m['id'] == id_)['loc']

    def loc_de(self, **camp):
        return self.loc_mesaj(self.mesaj(**camp))

    def ion(self, text='Fa-mi un rezumat', **camp):
        r = self.scrie_ion(text, **camp)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['id']

    def randuri_fir(self):
        with asistent_fir.citire() as conn:
            return asistent_fir.toate(conn)

    def umple(self, **loc_si_cate):
        """Randuri vechi ale asistentului, cu `loc` explicit: `umple(lucru=300)`; id-uri m_<loc>_<n> nu merg (regex), deci hex incremental."""
        randuri = []
        for loc, cate in loc_si_cate.items():
            for i in range(cate):
                randuri.append({'id': 'm_%06x' % (len(randuri) + 1), 'ts': '2026-11-21T07:00:00Z', 'cine': 'asistent', 'tip': 'info',
                                'text': '%s %d' % (loc, i), 'stare': None, 'loc': loc})
        self.scrie_randuri('fir.jsonl', randuri)
        return randuri

    def numara(self):
        c = {l: 0 for l in LOCURI}
        for r in self.randuri_fir():
            c[r['loc']] += 1
        return c


# --------------------------------------------------------------------------- regulile

class Reguli(Loc):

    # 1. Ion
    def test_1_mesajul_lui_ion_e_chat(self):
        id_ = self.ion()
        m = next(m for m in self.noi() if m['id'] == id_)
        self.assertEqual(m['loc'], 'chat')

    def test_1_loc_de_la_ion_se_ignora_nu_se_respinge(self):
        for valoare in ('sistem', 'lucru', 'nu-exista', 5, None, ['chat']):
            with self.subTest(loc=valoare):
                for token in (DEVICE, FULL):
                    r = self.scrie_ion('x', token=token, loc=valoare)
                    self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
                    self.assertEqual(self.loc_mesaj(r.get_json()['id']), 'chat')

    def test_1_ion_raspunde_unui_mesaj_din_alt_loc_tot_in_chat(self):
        lucru = self.mesaj(tip='lucreaza')
        self.assertEqual(self.loc_mesaj(lucru), 'lucru')
        id_ = self.ion('si?', raspuns_la=lucru)
        self.assertEqual(self.loc_mesaj(id_), 'chat')

    def test_1_raspunsul_lui_ion_la_intrebare_si_cardul_sunt_chat(self):
        q = self.mesaj(tip='intrebare', optiuni=OPTIUNI)
        r = self.client.post('/api/asistent/fir', json={'text': 'PC job', 'raspuns_la': q, 'alegere': 'pc-job'}, headers=self.h(DEVICE))
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual(self.loc_mesaj(r.get_json()['id']), 'chat')
        self.assertEqual(self.loc_mesaj(q), 'chat', 'intrebarea isi pastreaza locul la raspuns')

    # 2. brief
    def test_2_brief_e_chat(self):
        self.assertEqual(self.loc_de(tip='brief'), 'chat')
        self.assertEqual(self.loc_de(tip='brief', task_id='t-1'), 'chat')

    # 3. alerta
    def test_3_alerta_e_sistem(self):
        self.assertEqual(self.loc_de(tip='alerta'), 'sistem')

    def test_3_alerta_ramane_sistem_chiar_ca_raspuns_la_un_mesaj_din_chat(self):
        self.assertEqual(self.loc_de(tip='alerta', raspuns_la=self.ion()), 'sistem')
        self.assertEqual(self.loc_de(tip='alerta', task_id='t-9'), 'sistem')

    # 4. raspuns_la
    def test_4_raspuns_la_un_mesaj_din_chat(self):
        p = self.ion()
        asteptat = {'lucreaza': 'lucru', 'asteapta': 'lucru', 'raspuns': 'chat', 'intrebare': 'chat', 'rezultat': 'chat', 'info': 'chat'}
        for tip, loc in asteptat.items():
            with self.subTest(tip=tip):
                camp = {'optiuni': OPTIUNI} if tip in ('intrebare', 'asteapta') else {}
                self.assertEqual(self.loc_de(tip=tip, raspuns_la=p, **camp), loc)

    def test_4_info_cu_task_id_raspuns_la_chat_e_lucru_dar_rezultatul_cu_task_id_ramane_chat(self):
        p = self.ion()
        self.assertEqual(self.loc_de(tip='info', raspuns_la=p, task_id='t-1'), 'lucru')
        self.assertEqual(self.loc_de(tip='rezultat', raspuns_la=p, task_id='t-1'), 'chat')
        self.assertEqual(self.loc_de(tip='raspuns', raspuns_la=p, task_id='t-1'), 'chat')

    def test_4_raspuns_la_un_mesaj_din_alt_loc_ia_locul_lui(self):
        for loc_parinte, tip_parinte in (('lucru', 'lucreaza'), ('activitate', 'info'), ('sistem', 'alerta'), ('idei', 'info')):
            camp = {'loc': 'idei'} if loc_parinte == 'idei' else {}
            parinte = self.mesaj(tip=tip_parinte, **camp)
            self.assertEqual(self.loc_mesaj(parinte), loc_parinte)
            for tip in ('raspuns', 'rezultat', 'info', 'lucreaza'):
                with self.subTest(parinte=loc_parinte, tip=tip):
                    self.assertEqual(self.loc_de(tip=tip, raspuns_la=parinte), loc_parinte)

    def test_4_raspuns_la_un_mesaj_inexistent_trece_la_regulile_urmatoare(self):
        fantoma = 'm_ffffff'
        self.assertEqual(self.loc_de(tip='rezultat', raspuns_la=fantoma), 'activitate')        # 6
        self.assertEqual(self.loc_de(tip='lucreaza', raspuns_la=fantoma), 'lucru')             # 7
        self.assertEqual(self.loc_de(tip='info', raspuns_la=fantoma), 'activitate')            # 8
        self.assertEqual(self.loc_de(tip='raspuns', raspuns_la=fantoma), 'chat')               # 9
        self.assertEqual(self.loc_de(tip='info', raspuns_la=fantoma, task_id='t-x'), 'lucru')  # 5: fara mesaj mai vechi, neceruta

    # 5. task_id
    def test_5_lucrarea_ceruta_de_un_mesaj_din_chat(self):
        """Primul mesaj cu `task_id` e al lui Ion (conducatorul pune `task_id` pe mesajul lui, la `preluat`): lucrarea e ceruta."""
        ion = self.ion()
        self.assertEqual(self.stare(ion, 'preluat', task_id='t-1').status_code, 200)
        self.assertEqual(self.loc_de(tip='rezultat', task_id='t-1'), 'chat')
        for tip in ('lucreaza', 'info', 'raspuns'):
            with self.subTest(tip=tip):
                self.assertEqual(self.loc_de(tip=tip, task_id='t-1'), 'lucru')
        q = self.loc_de(tip='intrebare', task_id='t-1', optiuni=OPTIUNI)
        self.assertEqual(q, 'lucru', 'regula 5 spune: orice altceva decat `rezultat` -> lucru')

    def test_5_lucrarea_ceruta_prin_mesajul_la_care_raspunde_primul_mesaj(self):
        ion = self.ion()
        prim = self.mesaj(tip='lucreaza', task_id='t-2', raspuns_la=ion)             # regula 4: lucru; raspunde la un mesaj din chat
        self.assertEqual(self.loc_mesaj(prim), 'lucru')
        self.assertEqual(self.loc_de(tip='rezultat', task_id='t-2'), 'chat')

    def test_5_lucrarea_neceruta(self):
        prim = self.mesaj(tip='info', task_id='t-3')                                 # fara raspuns_la: regula 5, fara mesaj mai vechi
        self.assertEqual(self.loc_mesaj(prim), 'lucru')
        self.assertEqual(self.loc_de(tip='rezultat', task_id='t-3'), 'activitate')
        self.assertEqual(self.loc_de(tip='raspuns', task_id='t-3'), 'lucru')
        self.assertEqual(self.loc_de(tip='rezultat', task_id='t-fara-istoric'), 'activitate')

    def test_5_conteaza_doar_cel_mai_vechi_mesaj_cu_task_id(self):
        self.mesaj(tip='info', task_id='t-4')                                         # lucru, neceruta
        ion = self.ion()
        self.stare(ion, 'preluat', task_id='t-4')                                     # un mesaj din chat apare mai tarziu cu acelasi task_id
        self.assertEqual(self.loc_de(tip='rezultat', task_id='t-4'), 'activitate')

    # 6-9. fara legaturi
    def test_6_rezultat_nerecerut_e_activitate(self):
        self.assertEqual(self.loc_de(tip='rezultat'), 'activitate')

    def test_7_lucreaza_si_asteapta_sunt_lucru(self):
        self.assertEqual(self.loc_de(tip='lucreaza'), 'lucru')
        self.assertEqual(self.loc_de(tip='asteapta', optiuni=OPTIUNI), 'lucru')

    def test_8_info_e_activitate(self):
        self.assertEqual(self.loc_de(tip='info'), 'activitate')

    def test_9_restul_e_chat(self):
        self.assertEqual(self.loc_de(tip='raspuns'), 'chat')
        self.assertEqual(self.loc_de(tip='intrebare', optiuni=OPTIUNI), 'chat')

    def test_raspuns_la_un_mesaj_din_chat_prin_lant_de_raspunsuri(self):
        """Raspunsul la un `raspuns` (chat) e tot chat; la o linie de lucru, tot lucru."""
        r1 = self.mesaj(tip='raspuns')
        self.assertEqual(self.loc_de(tip='rezultat', raspuns_la=r1), 'chat')
        l1 = self.mesaj(tip='lucreaza', raspuns_la=self.ion())
        self.assertEqual(self.loc_de(tip='rezultat', raspuns_la=l1), 'lucru')


# --------------------------------------------------------------------------- explicit

class Explicit(Loc):

    def test_loc_explicit_bate_regulile(self):
        for loc in LOCURI:
            for tip in ('info', 'alerta', 'brief', 'lucreaza', 'rezultat', 'raspuns'):
                with self.subTest(loc=loc, tip=tip):
                    self.assertEqual(self.loc_de(tip=tip, loc=loc), loc)

    def test_loc_explicit_bate_si_mostenirea_si_task_id(self):
        p = self.ion()
        self.assertEqual(self.loc_de(tip='lucreaza', raspuns_la=p, loc='chat'), 'chat')
        self.assertEqual(self.loc_de(tip='rezultat', task_id='t-1', loc='idei'), 'idei')

    def test_loc_invalid_da_400_si_nu_scrie_nimic(self):
        inainte = len(self.randuri_fir())
        for valoare in ('Chat', 'altul', '', 7, True, ['chat'], {'a': 1}):
            with self.subTest(loc=valoare):
                r = self.scrie_asistent(loc=valoare)
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn('loc', r.get_json()['error'])
        self.assertEqual(len(self.randuri_fir()), inainte)

    def test_loc_null_inseamna_fara_loc(self):
        self.assertEqual(self.loc_de(tip='info', loc=None), 'activitate')

    def test_loc_explicit_pe_mesajul_cu_detalii_si_atasamente_se_pastreaza(self):
        id_ = self.mesaj(tip='rezultat', loc='idei', detalii='# Lot\nx')
        self.assertEqual(self.loc_mesaj(id_), 'idei')

    def test_editarea_si_starea_nu_schimba_locul(self):
        l = self.mesaj(tip='lucreaza', text='pas 1')
        self.assertEqual(self.client.put('/api/asistent/fir/%s' % l, json={'text': 'pas 2'}, headers=self.h(FULL)).status_code, 200)
        self.assertEqual(self.loc_mesaj(l), 'lucru')
        self.assertEqual(self.client.put('/api/asistent/fir/%s/detalii' % l, json={'detalii': 'd'}, headers=self.h(FULL)).status_code, 200)
        self.assertEqual(self.loc_mesaj(l), 'lucru')
        ion = self.ion()
        self.assertEqual(self.stare(ion, 'preluat').status_code, 200)
        self.assertEqual(self.stare(ion, 'gata').status_code, 200)
        self.assertEqual(self.loc_mesaj(ion), 'chat')
        self.assertEqual(self.numara_in_coloana(), self.numara_in_document())

    def numara_in_coloana(self):
        with asistent_fir.citire() as conn:
            return sorted(tuple(r) for r in conn.execute('SELECT id, loc FROM asistent_fir').fetchall())

    def numara_in_document(self):
        return sorted((r['id'], r['loc']) for r in self.randuri_fir())

    def test_coloana_si_documentul_au_acelasi_loc(self):
        for tip in ('info', 'alerta', 'lucreaza', 'raspuns', 'rezultat'):
            self.mesaj(tip=tip)
        self.ion()
        self.mesaj(tip='info', loc='idei')
        self.assertEqual(self.numara_in_coloana(), self.numara_in_document())
        self.assertEqual({l for _, l in self.numara_in_coloana()}, {'activitate', 'sistem', 'lucru', 'chat', 'idei'})


# --------------------------------------------------------------------------- completarea randurilor vechi

class CompletareV50(CuBazaNoua):
    """v49 -> v50: `loc` pe randurile existente, in ordinea firului."""

    _ruleaza_pe = MigrareaV44._ruleaza_pe

    SQL_V49 = '''CREATE TABLE asistent_fir (pos INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE, ts TEXT, cine TEXT, tip TEXT, stare TEXT,
        conversatie TEXT, n INTEGER, deschisa INTEGER NOT NULL DEFAULT 0, rev INTEGER NOT NULL DEFAULT 0, rand TEXT NOT NULL)'''

    def _baza_v49(self, randuri):
        cale = os.path.join(tempfile.mkdtemp(prefix='pif-v49-'), 'v49.db')
        self.addCleanup(shutil.rmtree, os.path.dirname(cale), ignore_errors=True)
        shutil.copyfile(self.db, cale)
        c = sqlite3.connect(cale)
        try:
            c.execute('DROP TABLE asistent_fir')
            c.execute(self.SQL_V49)
            c.execute('UPDATE schema_version SET version = 49')
            for ix, (document, rev) in enumerate(randuri, 1):
                d = json.loads(document) if isinstance(document, str) and document.startswith('{') else None
                c.execute('INSERT INTO asistent_fir (id, ts, cine, tip, stare, rev, rand) VALUES (?,?,?,?,?,?,?)',
                          ((d or {}).get('id', 'm_%06x' % (900 + ix)), None, (d or {}).get('cine'), (d or {}).get('tip'), None, rev, document))
            c.commit()
        finally:
            c.close()
        return cale

    @staticmethod
    def _fir(cale):
        c = sqlite3.connect(cale)
        try:
            return c.execute('SELECT id, loc, rev, rand FROM asistent_fir ORDER BY pos').fetchall()
        finally:
            c.close()

    @staticmethod
    def _r(id_, cine='asistent', tip='info', **camp):
        return json.dumps(dict({'id': id_, 'cine': cine, 'tip': tip, 'text': 'x'}, **camp)), 100

    def _randuri_de_proba(self):
        r = self._r
        return [r('m_000001', cine='ion', tip='mesaj'),                                                    # 1 chat
                r('m_000002', tip='lucreaza', raspuns_la='m_000001', task_id='t1'),                          # 4 lucru
                r('m_000003', tip='rezultat', task_id='t1'),                                                 # 5 ceruta (primul t1 raspunde la un mesaj din chat) -> chat
                r('m_000004', tip='info'),                                                                   # 8 activitate
                r('m_000005', tip='rezultat', task_id='t9'),                                                 # 5 neceruta -> activitate
                r('m_000006', tip='alerta'),                                                                 # 3 sistem
                r('m_000007', tip='raspuns', raspuns_la='m_000004'),                                         # 4 mosteneste activitate
                r('m_000008', tip='info', loc='idei'),                                                       # documentul are deja loc (coloana nu): coloana il ia, documentul ramane
                r('m_000009', tip='brief'),                                                                  # 2 chat
                r('m_00000a', tip='rezultat'),                                                               # 6 activitate
                ('nu e json', 100)]

    def test_baza_v49_primeste_coloana_indexul_si_loc_pe_fiecare_rand(self):
        import database
        cale = self._baza_v49(self._randuri_de_proba())
        self._ruleaza_pe(cale, database.run_migrations)
        c = sqlite3.connect(cale)
        try:
            self.assertEqual(c.execute('SELECT MAX(version) FROM schema_version').fetchone()[0], database.SCHEMA_VERSION)
            self.assertGreaterEqual(database.SCHEMA_VERSION, 50)
            self.assertIn('loc', [r[1] for r in c.execute('PRAGMA table_info(asistent_fir)')])
            self.assertIn('idx_asistent_fir_loc', {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'index'")})
        finally:
            c.close()
        fir = self._fir(cale)
        self.assertEqual([(i, l) for i, l, _, _ in fir],
                         [('m_000001', 'chat'), ('m_000002', 'lucru'), ('m_000003', 'chat'), ('m_000004', 'activitate'),
                          ('m_000005', 'activitate'), ('m_000006', 'sistem'), ('m_000007', 'activitate'), ('m_000008', 'idei'),
                          ('m_000009', 'chat'), ('m_00000a', 'activitate'), (fir[-1][0], 'chat')])
        for _, loc, _, rand in fir[:-1]:
            self.assertEqual(json.loads(rand)['loc'], loc, 'documentul poarta acelasi loc ca si coloana')
        self.assertEqual(fir[-1][3], 'nu e json', 'un document ilizibil nu se atinge')

    def test_a_doua_rulare_nu_atinge_nimic(self):
        import database
        cale = self._baza_v49(self._randuri_de_proba())
        self._ruleaza_pe(cale, database.run_migrations)
        inainte = MigrareaV46._tot(cale)
        fir = self._fir(cale)
        self._ruleaza_pe(cale, database.run_migrations)
        self._ruleaza_pe(cale, database.migrate_v49_to_v50)
        self.assertEqual(MigrareaV46._tot(cale), inainte)
        self.assertEqual(self._fir(cale), fir)

    def test_un_rand_care_are_deja_loc_ramane_si_da_context_celor_de_dupa_el(self):
        import database
        cale = self._baza_v49([self._r('m_000001', cine='ion', tip='mesaj'), self._r('m_000002', tip='info', task_id='t1')])
        self._ruleaza_pe(cale, database.run_migrations)                                       # completeaza ambele (chat, lucru)
        c = sqlite3.connect(cale)
        try:
            c.execute("UPDATE asistent_fir SET loc = 'idei', rand = ? WHERE id = 'm_000002'",
                      (json.dumps({'id': 'm_000002', 'cine': 'asistent', 'tip': 'info', 'task_id': 't1', 'loc': 'idei'}),))
            c.execute("INSERT INTO asistent_fir (id, rev, rand) VALUES ('m_000003', 100, ?)",
                      (json.dumps({'id': 'm_000003', 'cine': 'asistent', 'tip': 'raspuns', 'raspuns_la': 'm_000002'}),))
            c.execute("INSERT INTO asistent_fir (id, rev, rand) VALUES ('m_000004', 100, ?)",
                      (json.dumps({'id': 'm_000004', 'cine': 'asistent', 'tip': 'rezultat', 'task_id': 't1'}),))
            c.commit()
        finally:
            c.close()
        inainte = self._fir(cale)
        self._ruleaza_pe(cale, database.run_migrations)
        dupa = self._fir(cale)
        self.assertEqual(dupa[:2], inainte[:2], 'randurile cu loc nu se ating (nici locul, nici rev)')
        self.assertEqual([l for _, l, _, _ in dupa], ['chat', 'idei', 'idei', 'activitate'],
                         'm_000003 mosteneste `idei` de la m_000002; m_000004: primul mesaj cu t1 (m_000002, idei) nu e in chat -> neceruta -> activitate')

    def test_randurile_completate_primesc_rev_nou_in_ordinea_firului_cele_atinse_deja_nu(self):
        import database
        cale = self._baza_v49(self._randuri_de_proba())
        self._ruleaza_pe(cale, database.run_migrations)
        fir = self._fir(cale)
        completate = [rev for id_, _, rev, _ in fir[:-1] if id_ != 'm_000008']
        self.assertTrue(all(isinstance(r, int) and r > 100 for r in completate))
        self.assertEqual(completate, sorted(set(completate)), 'rev crescator in ordinea firului: un client cu `?dupa=` primeste mesajele vechi cu campul nou')
        self.assertEqual({id_: rev for id_, _, rev, _ in fir}['m_000008'], 100, 'randul cu loc in document: doar coloana, fara rev nou')

    def test_baza_noua_are_coloana_si_indexul(self):
        c = sqlite3.connect(self.db)
        try:
            self.assertEqual([r[1] for r in c.execute('PRAGMA table_info(asistent_fir)')][-1], 'loc')
            self.assertIn('idx_asistent_fir_loc', {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'index'")})
        finally:
            c.close()

    def test_self_heal_o_baza_v49_la_versiunea_50(self):
        """Un db-upload al unei baze de dinainte de v50 peste una la v50: la pornire coloana si `loc` revin."""
        import database
        cale = self._baza_v49([self._r('m_000001', cine='ion', tip='mesaj')])
        c = sqlite3.connect(cale)
        c.execute('UPDATE schema_version SET version = 50')
        c.commit()
        c.close()
        self._ruleaza_pe(cale, database.run_migrations)
        self.assertEqual([(i, l) for i, l, _, _ in self._fir(cale)], [('m_000001', 'chat')])

    def test_magazia_firului_completeaza_cand_baza_e_inlocuita_sub_proces(self):
        """`asistent_fir.conexiune` cheama `asigura_asistent_fir` cand fisierul bazei s-a schimbat (db-upload): fara repornire, firul are `loc`."""
        import database
        cale = self._baza_v49([self._r('m_000001', cine='ion', tip='mesaj'), self._r('m_000002', tip='info')])
        inainte, cheie = database.DATABASE_PATH, dict(asistent_fir._ASIGURAT)
        database.DATABASE_PATH = cale
        asistent_fir._ASIGURAT['cheie'] = None
        try:
            with asistent_fir.citire() as conn:
                self.assertEqual([(r['id'], r['loc']) for r in asistent_fir.toate(conn)], [('m_000001', 'chat'), ('m_000002', 'activitate')])
        finally:
            database.DATABASE_PATH = inainte
            asistent_fir._ASIGURAT.update(cheie)

    def test_completarea_pe_un_fir_mare_ruleaza_repede(self):
        """Un fir de ~1500 de randuri (3 plafoane pline) se completeaza in cateva zeci de milisecunde, nu in secunde."""
        import database
        import time
        randuri = [self._r('m_%06x' % i, tip=('lucreaza', 'info', 'rezultat', 'raspuns')[i % 4], task_id='t%d' % (i % 40) if i % 3 == 0 else None)
                   for i in range(1, 1501)]
        cale = self._baza_v49(randuri)
        t0 = time.monotonic()
        self._ruleaza_pe(cale, database.run_migrations)
        self.assertLess(time.monotonic() - t0, 5.0)
        self.assertEqual(sum(1 for _, l, _, _ in self._fir(cale) if l is None), 0)


# --------------------------------------------------------------------------- plafoane

class Plafoane(Loc):

    def test_constantele(self):
        self.assertEqual(asistent_loc.PLAFOANE, {'chat': 500, 'lucru': 300, 'activitate': 300, 'sistem': 300, 'idei': 300, 'stiri': 300})
        self.assertEqual(asistent.MAX_RANDURI_FIR, 500)

    def test_fiecare_loc_necesar_tine_plafonul_lui_si_ceilalti_nu_se_ating(self):
        for loc, plafon in asistent_loc.PLAFOANE.items():
            with self.subTest(loc=loc):
                alt = [l for l in LOCURI if l != loc]
                self.umple(**{loc: plafon, alt[0]: 5, alt[1]: 7})
                self.mesaj(tip='info', text='nou', loc=loc)
                numarate = self.numara()
                self.assertEqual(numarate[loc], plafon, 'a cazut un singur rand: cel mai vechi al locului')
                self.assertEqual((numarate[alt[0]], numarate[alt[1]]), (5, 7), 'celelalte locuri nu pierd nimic')
                texte = [r['text'] for r in self.randuri_fir() if r['loc'] == loc]
                self.assertNotIn('%s 0' % loc, texte)
                self.assertIn('%s 1' % loc, texte)
                self.assertEqual(texte[-1], 'nou')

    def test_chat_plin_nu_scoate_mesaje_din_lucru_si_invers(self):
        self.umple(chat=500, lucru=300)
        self.mesaj(tip='raspuns', text='nou chat')
        self.assertEqual(self.numara()['chat'], 500)
        self.assertEqual(self.numara()['lucru'], 300)
        self.mesaj(tip='lucreaza', text='nou lucru')
        self.assertEqual(self.numara(), {'chat': 500, 'lucru': 300, 'activitate': 0, 'sistem': 0, 'idei': 0, 'stiri': 0})

    def test_un_loc_sub_plafon_nu_pierde_nimic_desi_firul_are_peste_500_in_total(self):
        self.umple(chat=400, lucru=200, activitate=200)
        self.mesaj(tip='alerta')
        self.assertEqual(self.numara(), {'chat': 400, 'lucru': 200, 'activitate': 200, 'sistem': 1, 'idei': 0, 'stiri': 0})

    def test_intrebarea_deschisa_dintr_un_loc_de_300_nu_cade(self):
        randuri = [{'id': 'm_000001', 'ts': '2026-11-21T06:00:00Z', 'cine': 'asistent', 'tip': 'asteapta', 'text': 'Astept', 'optiuni': OPTIUNI,
                    'stare': None, 'loc': 'lucru'}]
        randuri += [{'id': 'm_%06x' % (i + 10), 'ts': '2026-11-21T07:00:00Z', 'cine': 'asistent', 'tip': 'lucreaza', 'text': 'x', 'stare': None,
                     'loc': 'lucru'} for i in range(299)]
        self.scrie_randuri('fir.jsonl', randuri)
        self.mesaj(tip='lucreaza', text='nou')
        ids = [r['id'] for r in self.randuri_fir()]
        self.assertEqual((len(ids), ids[0]), (300, 'm_000001'), 'asteapta fara raspuns ramane; a cazut cel mai vechi `lucreaza`')
        self.assertNotIn('m_00000a', ids)

    def test_mesajul_lui_ion_nou_sau_preluat_nu_cade_la_plafonul_chat(self):
        randuri = [{'id': 'm_%06x' % (i + 1), 'ts': '2026-11-21T07:00:00Z', 'cine': 'ion', 'tip': 'mesaj', 'text': 'x', 'sursa': 'scris',
                    'stare': 'nou' if i < 2 else 'gata'} for i in range(500)]
        self.scrie_randuri('fir.jsonl', randuri)
        self.mesaj(tip='raspuns', text='nou')
        ids = [r['id'] for r in self.randuri_fir()]
        self.assertEqual(len(ids), 500)
        self.assertEqual(ids[:2], ['m_000001', 'm_000002'])
        self.assertNotIn('m_000003', ids)

    def test_cu_tot_plafonul_plin_de_munca_deschisa_cade_cea_mai_veche_ca_inainte(self):
        randuri = [{'id': 'm_%06x' % (i + 1), 'ts': '2026-11-21T07:00:00Z', 'cine': 'asistent', 'tip': 'asteapta', 'text': 'x', 'optiuni': OPTIUNI,
                    'stare': None, 'loc': 'idei'} for i in range(300)]
        self.scrie_randuri('fir.jsonl', randuri)
        self.mesaj(tip='info', loc='idei', text='nou')
        ids = [r['id'] for r in self.randuri_fir()]
        self.assertEqual((len(ids), ids[0]), (300, 'm_000002'))

    def test_raspunsul_la_o_intrebare_dintr_un_loc_plin_o_gaseste_si_o_pastreaza(self):
        """`pastreaza`: intrebarea la care Ion tocmai a raspuns nu cade in aceeasi scriere, oricare i-ar fi locul."""
        q = {'id': 'm_000001', 'ts': '2026-11-21T06:00:00Z', 'cine': 'asistent', 'tip': 'intrebare', 'text': 'Unde?', 'optiuni': OPTIUNI,
             'stare': None, 'loc': 'chat'}
        self.scrie_randuri('fir.jsonl', [q] + [{'id': 'm_%06x' % (i + 10), 'ts': '2026-11-21T07:00:00Z', 'cine': 'asistent', 'tip': 'info',
                                                'text': 'x', 'stare': None, 'loc': 'chat'} for i in range(499)])
        r = self.client.post('/api/asistent/fir', json={'text': 'PC job', 'raspuns_la': 'm_000001', 'alegere': 'pc-job'}, headers=self.h(DEVICE))
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        ids = [x['id'] for x in self.randuri_fir()]
        self.assertEqual((len(ids), ids[0]), (500, 'm_000001'))


# --------------------------------------------------------------------------- push

class PushPeLoc(Loc):
    """Push-ul pleaca doar la cerere (`push` in corp), la fel pe orice `loc`: serverul n-are valori implicite pe `tip` sau pe `loc`
    (cine alege sa trimita notificare e conducatorul, prin corpul POST-ului)."""

    CAZURI = {'chat': {'tip': 'raspuns'}, 'lucru': {'tip': 'lucreaza'}, 'activitate': {'tip': 'info'},
              'sistem': {'tip': 'alerta'}, 'idei': {'tip': 'info', 'loc': 'idei'}}

    def setUp(self):
        super().setUp()
        self.date = []
        self.iesire = {'trimise': 1, 'erori': [], 'nregistrate': []}

        def trimite(tokeni, date, prioritate, **kw):
            self.date.append((date['tip'], date['msg_id'], prioritate))
            return self.iesire
        self.patch(fcm, 'trimite_date', trimite)
        configurat = mock.patch.object(fcm, 'configurat', return_value=True)
        configurat.start()
        self.addCleanup(configurat.stop)
        self.token_push()

    def test_fara_push_in_corp_nu_pleaca_nimic_pe_niciun_loc(self):
        for loc, camp in self.CAZURI.items():
            with self.subTest(loc=loc):
                r = self.scrie_asistent(text='x', **camp)
                self.assertEqual(r.status_code, 201)
                self.assertEqual(r.get_json()['push'], {'incercat': False, 'trimise': 0, 'erori': [], 'motiv': None})
                self.assertEqual(self.loc_mesaj(r.get_json()['id']), loc)
        self.assertTrue(asistent.asteapta_push(5))
        self.assertEqual(self.date, [])

    def test_push_explicit_pleaca_pe_orice_loc(self):
        for loc, camp in self.CAZURI.items():
            with self.subTest(loc=loc):
                r = self.scrie_asistent(text='x', push={'prioritate': 'normal'}, **camp)
                self.assertEqual(r.get_json()['push'], {'incercat': True, 'trimise': 1, 'erori': [], 'motiv': 'in_coada'})
        self.assertTrue(asistent.asteapta_push(5))
        self.assertEqual(sorted(t for t, _, _ in self.date), sorted(['raspuns', 'lucreaza', 'info', 'alerta', 'info']))

    def test_mesajul_lui_ion_si_cel_scris_de_server_nu_trimit_push(self):
        self.ion()
        self.assertTrue(asistent.asteapta_push(5))
        self.assertEqual(self.date, [])


# --------------------------------------------------------------------------- citire

class Citire(Loc):

    def fir_mixt(self):
        """130 de mesaje `chat`, 20 `lucru`, 4 `sistem` si 2 `idei`, amestecate; id-urile cresc in ordinea firului."""
        randuri, secventa = [], (['chat'] * 6 + ['lucru'] * 1 + ['chat'] * 7 + ['lucru'] * 2 + ['sistem'] + ['idei'])
        i = 0
        while len(randuri) < 156:
            loc = secventa[i % len(secventa)]
            i += 1
            randuri.append({'id': 'm_%06x' % (len(randuri) + 1), 'ts': '2026-11-21T07:00:00Z', 'cine': 'asistent', 'tip': 'info',
                            'text': '%s %d' % (loc, len(randuri) + 1), 'stare': None, 'loc': loc})
        with asistent_fir.scrie(REV0, taie=False) as t:                  # cu `rev` (scrie_randuri nu stampileaza): fereastra si delta il folosesc
            t.conn.execute('DELETE FROM asistent_fir')
            for r in randuri:
                t.adauga(r)
        return randuri

    def citeste(self, **q):
        r = self.client.get('/api/asistent', headers=self.h(DEVICE), query_string=q)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def test_fiecare_mesaj_din_get_poarta_loc(self):
        self.fir_mixt()
        self.assertTrue(all(m['loc'] in LOCURI for m in self.citeste()['fir']))
        self.ion()
        self.assertTrue(all(m['loc'] == 'chat' for m in self.noi()))

    def test_fara_parametru_tot_firul_ca_pana_acum(self):
        randuri = self.fir_mixt()
        fir = self.citeste()['fir']
        self.assertEqual([m['id'] for m in fir], [r['id'] for r in randuri[-100:]])

    def test_filtru_pe_un_loc_da_ultimele_100_ale_lui(self):
        randuri = self.fir_mixt()
        chat = [r['id'] for r in randuri if r['loc'] == 'chat']
        self.assertGreater(len(chat), 100)
        fir = self.citeste(loc='chat')['fir']
        self.assertEqual([m['id'] for m in fir], chat[-100:])
        self.assertEqual({m['loc'] for m in fir}, {'chat'})
        lucru = [r['id'] for r in randuri if r['loc'] == 'lucru']
        self.assertEqual([m['id'] for m in self.citeste(loc='lucru')['fir']], lucru)

    def test_filtru_pe_mai_multe_locuri_pastreaza_ordinea_firului(self):
        randuri = self.fir_mixt()
        asteptat = [r['id'] for r in randuri if r['loc'] in ('sistem', 'idei')]
        for brut in ('sistem,idei', 'idei,sistem', ' idei , sistem', 'sistem,idei,sistem'):
            with self.subTest(loc=brut):
                self.assertEqual([m['id'] for m in self.citeste(loc=brut)['fir']], asteptat)
        self.assertEqual(self.citeste(loc='activitate')['fir'], [])

    def test_valoare_necunoscuta_sau_goala_da_400(self):
        for brut in ('altul', 'chat,altul', '', 'chat,', ',chat', 'chat,,lucru', 'CHAT'):
            with self.subTest(loc=brut):
                r = self.client.get('/api/asistent', headers=self.h(DEVICE), query_string={'loc': brut})
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn('loc', r.get_json()['error'])

    def test_delta_cu_filtru_si_fir_rev_global(self):
        self.fir_mixt()
        v = self.citeste(loc='chat')
        self.assertEqual((v['fir_delta'], v['fir_rev'] > 0), (False, True))
        rev = v['fir_rev']
        self.mesaj(tip='lucreaza', text='nou lucru')
        self.mesaj(tip='raspuns', text='nou chat')
        chat = self.citeste(loc='chat', dupa=rev)
        self.assertEqual((chat['fir_delta'], [m['text'] for m in chat['fir']]), (True, ['nou chat']))
        lucru = self.citeste(loc='lucru', dupa=rev)
        self.assertEqual([m['text'] for m in lucru['fir']], ['nou lucru'])
        self.assertEqual(chat['fir_rev'], lucru['fir_rev'], 'fir_rev e al intregului fir, nu al filtrului')
        toate = self.citeste(dupa=rev)
        self.assertEqual([m['text'] for m in toate['fir']], ['nou lucru', 'nou chat'])

    def test_etag_difera_intre_filtre(self):
        self.fir_mixt()
        a = self.client.get('/api/asistent', headers=self.h(DEVICE), query_string={'loc': 'chat'})
        b = self.client.get('/api/asistent', headers=self.h(DEVICE), query_string={'loc': 'idei'})
        self.assertNotEqual(a.headers['ETag'], b.headers['ETag'])
        c = self.client.get('/api/asistent', headers=dict(self.h(DEVICE), **{'If-None-Match': a.headers['ETag']}), query_string={'loc': 'chat'})
        self.assertEqual(c.status_code, 304)

    def test_capabilitatea_loc(self):
        for token in (DEVICE, FULL):
            self.assertIn('loc', self.vedere(token)['capabilitati'])
        self.assertIn('loc', asistent.CAPABILITATI)


if __name__ == '__main__':
    unittest.main()
