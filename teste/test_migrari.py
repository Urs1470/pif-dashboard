"""Schema pe o baza GOALA: ajunge la versiunea curenta si are toate tabelele.

De ce: `init_db()` si migrarile v1..vN rulau doar peste copii ale unei baze deja
migrate — `smoke_ui` porneste pe copia locala, care e de mult la zi — deci o migrare
care crapa pe o instalare noua (o restaurare, o masina noua) nu se vedea nicaieri.
Ia si locul lui `db_table_check` din `test_suite`, care cauta `VALID_TABLES` in copia
locala a bazei (gitignored, veche) in loc de schema pe care o scrie codul.
"""

import os
import sqlite3
import unittest

from _baza import CuBazaNoua


def _schema(cale):
    c = sqlite3.connect(cale)
    try:
        return c.execute(
            "SELECT type, name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' "
            "ORDER BY type, name").fetchall()
    finally:
        c.close()


class SchemaDeLaZero(CuBazaNoua):

    def test_versiunea_e_cea_curenta(self):
        import database
        c = sqlite3.connect(self.db)
        try:
            v = c.execute('SELECT MAX(version) FROM schema_version').fetchone()[0]
        finally:
            c.close()
        self.assertEqual(v, database.SCHEMA_VERSION)

    def test_tabelele_permise_exista(self):
        from utils import VALID_TABLES
        tabele = {r[1] for r in _schema(self.db) if r[0] == 'table'}
        self.assertEqual(set(VALID_TABLES) - tabele, set(),
                         'tabele din VALID_TABLES pe care schema noua nu le creeaza')

    def test_a_doua_rulare_nu_schimba_schema(self):
        # Serverul ruleaza `init_db()` la fiecare pornire: pe o baza la zi n-are voie
        # sa adauge, sa stearga sau sa rescrie nimic.
        import database
        inainte = _schema(self.db)
        database.init_db()
        self.assertEqual(_schema(self.db), inainte)


def _forma(cale, tabela):
    """Coloanele si cheile straine ale unei tabele, fara ordinea coloanelor: o baza urcata din v43
    primeste coloanele noi la coada, una noua le are in locul din CREATE."""
    c = sqlite3.connect(cale)
    try:
        coloane = {(r[1], r[2], r[3], r[4], r[5]) for r in c.execute('PRAGMA table_info("%s")' % tabela)}
        chei = {(r[2], r[3], r[4], r[6]) for r in c.execute('PRAGMA foreign_key_list("%s")' % tabela)}
        return coloane, chei
    finally:
        c.close()


class MigrareaV44(CuBazaNoua):
    """v43 -> v44 (etapa 3 din Torqa): ancore, `recurenta_baza`, `sabloane`, `stari_proiect`."""

    NOI = {'tasks': ('implementare_id', 'decalaj_zile', 'recurenta_baza'), 'global_tasks': ('recurenta_baza',)}

    def _baza_v43(self):
        """O copie a bazei clasei coborata la forma v43: fara coloanele si tabelele noi, cu
        `schema_version` 43 si cateva randuri. Coborarea cu DROP COLUMN, fiindca v44 doar adauga."""
        import shutil
        import tempfile
        cale = os.path.join(tempfile.mkdtemp(prefix='pif-v43-'), 'v43.db')
        self.addCleanup(shutil.rmtree, os.path.dirname(cale), ignore_errors=True)
        shutil.copyfile(self.db, cale)
        c = sqlite3.connect(cale)
        try:
            for tabela, coloane in self.NOI.items():
                for coloana in coloane:
                    c.execute('ALTER TABLE %s DROP COLUMN %s' % (tabela, coloana))
            c.execute('DROP TABLE sabloane')
            c.execute('DROP TABLE stari_proiect')
            c.execute('ALTER TABLE proiecte DROP COLUMN nr_oferta')  # v45
            c.execute('UPDATE schema_version SET version = 43')
            c.execute("INSERT INTO proiecte (id, tip, nume, status) VALUES ('p1', 'PIF', 'Vechi', 'pregatire')")
            c.execute("INSERT INTO implementari (id, proiect_id, data_start) VALUES ('i1', 'p1', '2026-10-12')")
            c.execute("INSERT INTO tasks (id, proiect_id, titlu, status, data_scadenta, recurenta, created_at) "
                      "VALUES ('t1', 'p1', 'Vechi', 'to_do', '2026-10-14', 'zilnic', 'x')")
            c.execute("INSERT INTO global_tasks (id, titlu, data_scadenta, recurenta, sfera, ora) "
                      "VALUES ('g1', 'Global', '2026-10-15', 'lunar', 'personal', '07:30')")
            c.commit()
        finally:
            c.close()
        return cale

    def _ruleaza_pe(self, cale, functie):
        import database
        inainte = database.DATABASE_PATH
        database.DATABASE_PATH = cale
        try:
            functie()
        finally:
            database.DATABASE_PATH = inainte

    def test_baza_noua_are_tabelele_si_coloanele_v44(self):
        import database
        self.assertGreaterEqual(database.SCHEMA_VERSION, 44)
        c = sqlite3.connect(self.db)
        try:
            self.assertEqual(c.execute('SELECT MAX(version) FROM schema_version').fetchone()[0],
                             database.SCHEMA_VERSION)
            tabele = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            indexuri = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        finally:
            c.close()
        self.assertTrue({'sabloane', 'stari_proiect'} <= tabele)
        self.assertIn('idx_stari_proiect_proiect_data', indexuri)
        for tabela, coloane in self.NOI.items():
            self.assertTrue(set(coloane) <= {col[0] for col in _forma(self.db, tabela)[0]}, tabela)

    def test_o_baza_v43_urca_la_zi_cu_datele_intacte(self):
        import database
        cale = self._baza_v43()
        self._ruleaza_pe(cale, database.run_migrations)

        c = sqlite3.connect(cale)
        c.row_factory = sqlite3.Row
        try:
            self.assertEqual(c.execute('SELECT MAX(version) FROM schema_version').fetchone()[0],
                             database.SCHEMA_VERSION)
            t = dict(c.execute("SELECT * FROM tasks WHERE id = 't1'").fetchone())
            g = dict(c.execute("SELECT * FROM global_tasks WHERE id = 'g1'").fetchone())
            self.assertEqual((t['titlu'], t['data_scadenta'], t['recurenta']), ('Vechi', '2026-10-14', 'zilnic'))
            self.assertEqual((t['implementare_id'], t['decalaj_zile'], t['recurenta_baza']), (None, None, 'scadenta'))
            self.assertEqual((g['titlu'], g['sfera'], g['ora'], g['recurenta_baza']),
                             ('Global', 'personal', '07:30', 'scadenta'))
            self.assertEqual(c.execute("SELECT data_start FROM implementari WHERE id = 'i1'").fetchone()[0],
                             '2026-10-12')
            self.assertEqual(c.execute('SELECT COUNT(*) FROM sabloane').fetchone()[0], 0)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM stari_proiect').fetchone()[0], 0)
        finally:
            c.close()
        # Aceeasi forma ca pe o baza noua.
        for tabela in ('tasks', 'global_tasks', 'sabloane', 'stari_proiect'):
            self.assertEqual(_forma(cale, tabela), _forma(self.db, tabela), tabela)

    def test_migrarea_se_poate_repeta(self):
        import database
        cale = self._baza_v43()
        self._ruleaza_pe(cale, database.run_migrations)
        inainte = _schema(cale)
        self._ruleaza_pe(cale, database.migrate_v43_to_v44)
        self._ruleaza_pe(cale, database.init_db)
        self.assertEqual(_schema(cale), inainte)

    def test_self_heal_aduce_inapoi_ce_lipseste_chiar_cu_versiunea_44(self):
        # O restaurare de baza veche peste una la v44: versiunea spune 44, structura lipseste.
        import database
        cale = self._baza_v43()
        c = sqlite3.connect(cale)
        try:
            c.execute('UPDATE schema_version SET version = 44')
            c.commit()
        finally:
            c.close()
        self._ruleaza_pe(cale, database.run_migrations)
        for tabela in ('tasks', 'global_tasks', 'sabloane', 'stari_proiect'):
            self.assertEqual(_forma(cale, tabela), _forma(self.db, tabela), tabela)


class MigrareaV45(CuBazaNoua):
    """v44 -> v45: `proiecte.nr_oferta`, completata o data din primul `OF_..` din `nr_comanda`."""

    _ruleaza_pe = MigrareaV44._ruleaza_pe

    # Formele reale din productie (citite pe 2026-10-26), plus doua fara oferta.
    COMENZI = {
        'romkuvert': ('OF_26_23125 (ofertă semnată de client, 14.10.2026)', 'OF_26_23125'),
        'biochem': ('9RH1177 / OF_26_03018', 'OF_26_03018'),
        'duplex': ('OF_26_07123_R1 / PO 4504976437 (+ OF_26_14613 supliment contrapanou A12)', 'OF_26_07123_R1'),
        'tde': ('OF 250326E (ofertă)', None),
        'po': ('PO 4504978671', None),
        'gol': (None, None),
    }

    def _baza_v44(self, versiune=44):
        import shutil
        import tempfile
        cale = os.path.join(tempfile.mkdtemp(prefix='pif-v44-'), 'v44.db')
        self.addCleanup(shutil.rmtree, os.path.dirname(cale), ignore_errors=True)
        shutil.copyfile(self.db, cale)
        c = sqlite3.connect(cale)
        try:
            c.execute('ALTER TABLE proiecte DROP COLUMN nr_oferta')
            c.execute('UPDATE schema_version SET version = ?', (versiune,))
            for pid, (comanda, _) in self.COMENZI.items():
                c.execute("INSERT INTO proiecte (id, tip, nume, status, nr_comanda) VALUES (?, 'PIF', ?, 'pregatire', ?)",
                          (pid, pid, comanda))
            c.commit()
        finally:
            c.close()
        return cale

    def _oferte(self, cale):
        c = sqlite3.connect(cale)
        try:
            return {r[0]: (r[1], r[2]) for r in c.execute('SELECT id, nr_comanda, nr_oferta FROM proiecte')}
        finally:
            c.close()

    def test_baza_noua_are_coloana(self):
        self.assertIn('nr_oferta', {col[0] for col in _forma(self.db, 'proiecte')[0]})

    def test_o_baza_v44_primeste_oferta_si_comanda_ramane(self):
        import database
        cale = self._baza_v44()
        self._ruleaza_pe(cale, database.run_migrations)
        self.assertEqual(self._oferte(cale), {pid: (comanda, oferta) for pid, (comanda, oferta) in self.COMENZI.items()})
        self.assertEqual(_forma(cale, 'proiecte'), _forma(self.db, 'proiecte'))

    def test_a_doua_rulare_nu_suprascrie_ce_a_scris_ion(self):
        import database
        cale = self._baza_v44()
        self._ruleaza_pe(cale, database.run_migrations)
        c = sqlite3.connect(cale)
        try:
            c.execute("UPDATE proiecte SET nr_oferta = 'OF_26_14613' WHERE id = 'duplex'")
            c.execute("UPDATE proiecte SET nr_oferta = '' WHERE id = 'biochem'")
            c.commit()
        finally:
            c.close()
        self._ruleaza_pe(cale, database.migrate_v44_to_v45)
        self._ruleaza_pe(cale, database.run_migrations)
        oferte = self._oferte(cale)
        self.assertEqual(oferte['duplex'][1], 'OF_26_14613')
        self.assertEqual(oferte['biochem'][1], '')

    def test_self_heal_cu_versiunea_45_si_coloana_lipsa(self):
        # O restaurare de dinainte de v45 peste o baza la v45.
        import database
        cale = self._baza_v44(versiune=45)
        self._ruleaza_pe(cale, database.run_migrations)
        self.assertEqual(self._oferte(cale)['biochem'], ('9RH1177 / OF_26_03018', 'OF_26_03018'))
        self.assertEqual(_forma(cale, 'proiecte'), _forma(self.db, 'proiecte'))


class MigrareaV46(CuBazaNoua):
    """v45 -> v46: tabela `liste`, cu listele fixe `munca` si `personal`; nimic altceva nu se atinge."""

    _ruleaza_pe = MigrareaV44._ruleaza_pe

    FIXE = [('munca', 'Muncă', 'work', None, 0, 1), ('personal', 'Personal', 'person', None, 1, 1)]

    def _baza_v45(self, versiune=45):
        """Baza clasei coborata la v45 (fara `liste`), cu randuri in mai multe tabele, ca sa se vada ca
        migrarea nu le atinge: un task personal, unul de munca, un proiect cu perioada si task."""
        import shutil
        import tempfile
        cale = os.path.join(tempfile.mkdtemp(prefix='pif-v45-'), 'v45.db')
        self.addCleanup(shutil.rmtree, os.path.dirname(cale), ignore_errors=True)
        shutil.copyfile(self.db, cale)
        c = sqlite3.connect(cale)
        try:
            c.execute('DROP TABLE liste')
            c.execute('UPDATE schema_version SET version = ?', (versiune,))
            c.execute("INSERT INTO proiecte (id, tip, nume, status, nr_oferta) VALUES ('p1', 'PIF', 'Vechi', 'pregatire', 'OF_26_1')")
            c.execute("INSERT INTO implementari (id, proiect_id, data_start) VALUES ('i1', 'p1', '2026-10-12')")
            c.execute("INSERT INTO tasks (id, proiect_id, titlu, status, created_at) VALUES ('t1', 'p1', 'T', 'to_do', 'x')")
            c.execute("INSERT INTO global_tasks (id, titlu, sfera, ora) VALUES ('g1', 'Sala', 'personal', '07:30')")
            c.execute("INSERT INTO global_tasks (id, titlu, sfera, status) VALUES ('g2', 'Raport', 'munca', 'done')")
            c.execute("INSERT INTO sabloane (id, nume, continut) VALUES ('s1', 'S', '[]')")
            c.execute("INSERT INTO app_settings (key, value) VALUES ('k', 'v')")
            c.commit()
        finally:
            c.close()
        return cale

    @staticmethod
    def _tot(cale, fara=()):
        """{tabela: randurile ei sortate}, pentru toate tabelele in afara de `fara`."""
        c = sqlite3.connect(cale)
        try:
            tabele = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' "
                                              "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            return {t: sorted(c.execute('SELECT * FROM "%s"' % t).fetchall(), key=repr)
                    for t in tabele if t not in fara}
        finally:
            c.close()

    @staticmethod
    def _liste(cale):
        c = sqlite3.connect(cale)
        try:
            return c.execute('SELECT id, nume, iconita, culoare, ordine, fixa FROM liste ORDER BY ordine').fetchall()
        finally:
            c.close()

    def test_baza_noua_are_tabela_si_listele_fixe(self):
        import database
        self.assertGreaterEqual(database.SCHEMA_VERSION, 46)
        self.assertEqual(self._liste(self.db), self.FIXE)
        self.assertEqual({col[0] for col in _forma(self.db, 'liste')[0]},
                         {'id', 'nume', 'iconita', 'culoare', 'ordine', 'fixa', 'created_at', 'updated_at'})

    def test_o_baza_v45_urca_la_v46_cu_datele_intacte(self):
        import database
        cale = self._baza_v45()
        inainte = self._tot(cale)
        self.assertNotIn('liste', inainte)
        self._ruleaza_pe(cale, database.run_migrations)

        c = sqlite3.connect(cale)
        try:
            self.assertEqual(c.execute('SELECT MAX(version) FROM schema_version').fetchone()[0],
                             database.SCHEMA_VERSION)
        finally:
            c.close()
        self.assertEqual(self._liste(cale), self.FIXE)
        dupa = self._tot(cale, fara=('liste', 'schema_version'))       # versiunea se verifica mai sus
        self.assertEqual(dupa, {t: r for t, r in inainte.items() if t != 'schema_version'},
                         'nicio alta tabela nu s-a schimbat')
        self.assertEqual({t: len(r) for t, r in dupa.items()},
                         {t: len(r) for t, r in inainte.items() if t != 'schema_version'})
        self.assertEqual(_forma(cale, 'liste'), _forma(self.db, 'liste'))
        self.assertEqual(_forma(cale, 'global_tasks'), _forma(self.db, 'global_tasks'))

    def test_a_doua_rulare_nu_schimba_nimic(self):
        import database
        cale = self._baza_v45()
        self._ruleaza_pe(cale, database.run_migrations)
        dupa_prima = self._tot(cale)
        self._ruleaza_pe(cale, database.run_migrations)
        self._ruleaza_pe(cale, database.migrate_v45_to_v46)
        self.assertEqual(self._tot(cale), dupa_prima)

    def test_self_heal_cu_versiunea_46_si_tabela_lipsa(self):
        # Un restore de dinainte de v46 peste o baza la v46 (db-upload cu o baza veche).
        import database
        cale = self._baza_v45(versiune=46)
        inainte = self._tot(cale)
        self._ruleaza_pe(cale, database.run_migrations)
        self.assertEqual(self._liste(cale), self.FIXE)
        # `schema_version` urca la versiunea curenta (migrarile de dupa v46 ruleaza si ele).
        self.assertEqual(self._tot(cale, fara=('liste', 'schema_version')),
                         {t: r for t, r in inainte.items() if t != 'schema_version'})
        self.assertEqual(_forma(cale, 'liste'), _forma(self.db, 'liste'))

    def test_pornirea_pune_la_loc_o_lista_fixa_stearsa_si_nu_atinge_ce_a_schimbat_ion(self):
        import database
        cale = self._baza_v45()
        self._ruleaza_pe(cale, database.run_migrations)
        c = sqlite3.connect(cale)
        try:
            c.execute("UPDATE liste SET iconita = 'home', culoare = '#ff8800' WHERE id = 'munca'")
            c.execute("DELETE FROM liste WHERE id = 'personal'")                # dupa un restore fara `liste`
            c.execute("INSERT INTO liste (id, nume, iconita, ordine, fixa) VALUES ('casa', 'Casă', 'house', 2, 0)")
            c.commit()
        finally:
            c.close()
        self._ruleaza_pe(cale, database.run_migrations)
        liste = {r[0]: r for r in self._liste(cale)}
        self.assertEqual(liste['munca'][2:4], ('home', '#ff8800'))
        self.assertEqual(liste['personal'][1:], ('Personal', 'person', None, 1, 1))
        self.assertIn('casa', liste)


class MigrareaV47(CuBazaNoua):
    """v46 -> v47: `implementari.srp_activitate_id`, `srp_sincron_start`, `srp_sincron_end` (TEXT, nullable,
    fara implicit); nimic altceva nu se atinge, iar randurile existente raman cu NULL."""

    COLOANE = ('srp_activitate_id', 'srp_sincron_start', 'srp_sincron_end')

    _ruleaza_pe = MigrareaV44._ruleaza_pe

    def _baza_v46(self, versiune=46):
        """Baza clasei coborata la v46 (fara coloana), cu randuri in mai multe tabele."""
        import shutil
        import tempfile
        cale = os.path.join(tempfile.mkdtemp(prefix='pif-v46-'), 'v46.db')
        self.addCleanup(shutil.rmtree, os.path.dirname(cale), ignore_errors=True)
        shutil.copyfile(self.db, cale)
        c = sqlite3.connect(cale)
        try:
            for coloana in self.COLOANE:
                c.execute('ALTER TABLE implementari DROP COLUMN %s' % coloana)
            c.execute('UPDATE schema_version SET version = ?', (versiune,))
            c.execute("INSERT INTO proiecte (id, tip, nume, status) VALUES ('p1', 'PIF', 'Vechi', 'pregatire')")
            c.execute("INSERT INTO implementari (id, proiect_id, data_start, data_sfarsit, confirmata) "
                      "VALUES ('i1', 'p1', '2026-10-12', '2026-10-13', 1)")
            c.execute("INSERT INTO implementari (id, proiect_id, data_start) VALUES ('i2', 'p1', '2026-11-02')")
            c.execute("INSERT INTO tasks (id, proiect_id, titlu, status, created_at) VALUES ('t1', 'p1', 'T', 'to_do', 'x')")
            c.commit()
        finally:
            c.close()
        return cale

    @staticmethod
    def _coloane(cale):
        return [(r[1], r[2], r[3], r[4]) for r in sqlite3.connect(cale).execute('PRAGMA table_info(implementari)')]

    def test_baza_noua_are_coloana_si_versiunea_47(self):
        import database
        self.assertGreaterEqual(database.SCHEMA_VERSION, 47)
        for coloana in self.COLOANE:
            self.assertIn((coloana, 'TEXT', 0, None), self._coloane(self.db))

    def test_o_baza_v46_urca_la_v47_cu_randurile_neatinse(self):
        import database
        cale = self._baza_v46()
        self.assertFalse(set(self.COLOANE) & {c[0] for c in self._coloane(cale)})
        inainte = {t: r for t, r in MigrareaV46._tot(cale).items() if t != 'schema_version'}
        self._ruleaza_pe(cale, database.run_migrations)
        c = sqlite3.connect(cale)
        try:
            self.assertEqual(c.execute('SELECT MAX(version) FROM schema_version').fetchone()[0], database.SCHEMA_VERSION)
            self.assertEqual(c.execute('SELECT id, data_start, data_sfarsit, confirmata, srp_activitate_id, '
                                       'srp_sincron_start, srp_sincron_end FROM implementari ORDER BY id').fetchall(),
                             [('i1', '2026-10-12', '2026-10-13', 1, None, None, None),
                              ('i2', '2026-11-02', None, 0, None, None, None)])
        finally:
            c.close()
        dupa = {t: r for t, r in MigrareaV46._tot(cale).items() if t != 'schema_version'}
        for tabela in inainte:
            if tabela != 'implementari':
                self.assertEqual(dupa[tabela], inainte[tabela], tabela)
        self.assertEqual(_forma(cale, 'implementari'), _forma(self.db, 'implementari'))

    def test_a_doua_rulare_nu_schimba_nimic(self):
        import database
        cale = self._baza_v46()
        self._ruleaza_pe(cale, database.run_migrations)
        dupa_prima = MigrareaV46._tot(cale)
        self._ruleaza_pe(cale, database.run_migrations)
        self._ruleaza_pe(cale, database.migrate_v46_to_v47)
        self.assertEqual(MigrareaV46._tot(cale), dupa_prima)

    def test_migrarea_nu_suprascrie_o_legatura_deja_scrisa(self):
        import database
        cale = self._baza_v46()
        self._ruleaza_pe(cale, database.run_migrations)
        c = sqlite3.connect(cale)
        try:
            c.execute("UPDATE implementari SET srp_activitate_id = '1768390299999' WHERE id = 'i1'")
            c.commit()
        finally:
            c.close()
        self._ruleaza_pe(cale, database.migrate_v46_to_v47)
        self.assertEqual(sqlite3.connect(cale).execute(
            "SELECT srp_activitate_id FROM implementari WHERE id = 'i1'").fetchone()[0], '1768390299999')

    def test_o_baza_cu_doar_prima_coloana_primeste_si_celelalte_doua(self):
        # Starea unei baze care a rulat varianta veche a migrarii v47 (o singura coloana).
        import database
        cale = self._baza_v46()
        c = sqlite3.connect(cale)
        try:
            c.execute('ALTER TABLE implementari ADD COLUMN srp_activitate_id TEXT')
            c.execute("UPDATE implementari SET srp_activitate_id = 'x1' WHERE id = 'i1'")
            c.commit()
        finally:
            c.close()
        self._ruleaza_pe(cale, database.run_migrations)
        self.assertEqual(_forma(cale, 'implementari'), _forma(self.db, 'implementari'))
        self.assertEqual(sqlite3.connect(cale).execute(
            "SELECT srp_activitate_id, srp_sincron_start FROM implementari WHERE id = 'i1'").fetchone(), ('x1', None))

    def test_self_heal_cu_versiunea_47_si_coloana_lipsa(self):
        # O restaurare de dinainte de v47 (db-upload cu o baza veche) peste o baza la v47.
        import database
        cale = self._baza_v46(versiune=47)
        self._ruleaza_pe(cale, database.run_migrations)
        self.assertEqual(_forma(cale, 'implementari'), _forma(self.db, 'implementari'))
        self.assertEqual(sqlite3.connect(cale).execute('SELECT COUNT(*) FROM implementari').fetchone()[0], 2)


class MigrareaV49(CuBazaNoua):
    """v48 -> v49: tabela `asistent_fir` (firul asistentului) si indexurile ei. Aditiva: nicio alta tabela nu se schimba, iar o a doua
    rulare nu atinge randurile din fir. Importul fisierului vechi nu e pas de schema (vezi test_asistent, clasa `ImportFirVechi`)."""

    _ruleaza_pe = MigrareaV44._ruleaza_pe
    INDEXURI = {'idx_asistent_fir_rev', 'idx_asistent_fir_ts', 'idx_asistent_fir_cine_stare', 'idx_asistent_fir_conv'}

    def _baza_v48(self, versiune=48):
        """Baza clasei fara tabela firului, la v48, cu randuri in alte tabele."""
        import shutil
        import tempfile
        cale = os.path.join(tempfile.mkdtemp(prefix='pif-v48-'), 'v48.db')
        self.addCleanup(shutil.rmtree, os.path.dirname(cale), ignore_errors=True)
        shutil.copyfile(self.db, cale)
        c = sqlite3.connect(cale)
        try:
            c.execute('DROP TABLE asistent_fir')                       # scoate si indexurile
            c.execute('UPDATE schema_version SET version = ?', (versiune,))
            c.execute("INSERT INTO proiecte (id, tip, nume, status) VALUES ('p1', 'PIF', 'Vechi', 'pregatire')")
            c.commit()
        finally:
            c.close()
        return cale

    @staticmethod
    def _indexuri(cale):
        c = sqlite3.connect(cale)
        try:
            return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = 'asistent_fir'")}
        finally:
            c.close()

    def test_baza_noua_are_tabela_si_indexurile(self):
        import database
        self.assertGreaterEqual(database.SCHEMA_VERSION, 49)
        self.assertEqual(self._indexuri(self.db) & self.INDEXURI, self.INDEXURI)

    def test_o_baza_v48_urca_la_v49_cu_celelalte_tabele_neatinse(self):
        import database
        cale = self._baza_v48()
        self.assertEqual(self._indexuri(cale), set())
        inainte = {t: r for t, r in MigrareaV46._tot(cale).items() if t != 'schema_version'}
        self._ruleaza_pe(cale, database.run_migrations)
        c = sqlite3.connect(cale)
        try:
            self.assertEqual(c.execute('SELECT MAX(version) FROM schema_version').fetchone()[0], database.SCHEMA_VERSION)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM asistent_fir').fetchone()[0], 0)
        finally:
            c.close()
        self.assertEqual(self._indexuri(cale) & self.INDEXURI, self.INDEXURI)
        dupa = {t: r for t, r in MigrareaV46._tot(cale).items() if t != 'schema_version'}
        for tabela in inainte:
            self.assertEqual(dupa[tabela], inainte[tabela], tabela)
        self.assertEqual(_forma(cale, 'asistent_fir'), _forma(self.db, 'asistent_fir'))

    def test_a_doua_rulare_nu_atinge_firul(self):
        import database
        cale = self._baza_v48()
        self._ruleaza_pe(cale, database.run_migrations)
        c = sqlite3.connect(cale)
        try:
            c.execute("INSERT INTO asistent_fir (id, ts, cine, loc, rev, rand) VALUES ('m_000001', '2026-11-29T08:00:00Z', 'ion', 'chat', 5, '{\"id\": \"m_000001\", \"loc\": \"chat\"}')")
            c.commit()
        finally:
            c.close()
        inainte = MigrareaV46._tot(cale)
        self._ruleaza_pe(cale, database.run_migrations)
        self._ruleaza_pe(cale, database.migrate_v48_to_v49)
        self.assertEqual(MigrareaV46._tot(cale), inainte)

    def test_self_heal_cu_versiunea_49_si_tabela_lipsa(self):
        # Un db-upload al unei baze de dinainte de v49 peste una la v49: la pornire tabela revine, goala.
        import database
        cale = self._baza_v48(versiune=49)
        self._ruleaza_pe(cale, database.run_migrations)
        self.assertEqual(self._indexuri(cale) & self.INDEXURI, self.INDEXURI)
        self.assertEqual(_forma(cale, 'asistent_fir'), _forma(self.db, 'asistent_fir'))


class MigrareaV51(CuBazaNoua):
    """v50 -> v51: tabela `sabloane_stiri` si sablonul sistem `stirile-zilei`; nicio alta tabela nu se atinge."""

    _ruleaza_pe = MigrareaV44._ruleaza_pe
    _tot = staticmethod(MigrareaV46._tot)

    COLOANE = {'id', 'tip', 'nume', 'cerinta', 'surse', 'sectiuni', 'fereastra_ore', 'program', 'sistem', 'ordine', 'context',
               'cerut_la', 'rulare', 'creat', 'modificat'}

    def _baza_v50(self, versiune=50):
        """Baza clasei coborata la v50 (fara `sabloane_stiri`), cu randuri in alte tabele, ca sa se vada ca migrarea nu le atinge."""
        import shutil
        import tempfile
        cale = os.path.join(tempfile.mkdtemp(prefix='pif-v50-'), 'v50.db')
        self.addCleanup(shutil.rmtree, os.path.dirname(cale), ignore_errors=True)
        shutil.copyfile(self.db, cale)
        c = sqlite3.connect(cale)
        try:
            c.execute('DROP TABLE sabloane_stiri')
            c.execute('UPDATE schema_version SET version = ?', (versiune,))
            c.execute("INSERT INTO proiecte (id, tip, nume, status, nr_oferta) VALUES ('p1', 'PIF', 'Vechi', 'pregatire', 'OF_26_1')")
            c.execute("INSERT INTO global_tasks (id, titlu, sfera, ora) VALUES ('g1', 'Sala', 'personal', '07:30')")
            c.execute("INSERT INTO sabloane (id, nume, continut) VALUES ('s1', 'S', '[]')")
            c.execute("INSERT INTO app_settings (key, value) VALUES ('k', 'v')")
            c.commit()
        finally:
            c.close()
        return cale

    @staticmethod
    def _stiri(cale):
        c = sqlite3.connect(cale)
        try:
            return c.execute('SELECT * FROM sabloane_stiri ORDER BY id').fetchall()
        finally:
            c.close()

    def test_baza_noua_are_tabela_si_sablonul_sistem(self):
        import database
        self.assertGreaterEqual(database.SCHEMA_VERSION, 51)
        self.assertEqual({c[0] for c in _forma(self.db, 'sabloane_stiri')[0]}, self.COLOANE)
        r = self._stiri(self.db)
        self.assertEqual([x[:10] for x in r],
                         [('stirile-zilei', 'sablon', 'Știrile zilei', '', '[]', '[]', 24, '{"tip":"zilnic","ora":"06:00"}', 1, 0)])
        self.assertEqual(r[0][10:13], (None, None, '{}'))

    def test_o_baza_v50_urca_la_v51_cu_datele_intacte(self):
        import database
        cale = self._baza_v50()
        inainte = self._tot(cale)
        self.assertNotIn('sabloane_stiri', inainte)
        self._ruleaza_pe(cale, database.run_migrations)
        c = sqlite3.connect(cale)
        try:
            self.assertEqual(c.execute('SELECT MAX(version) FROM schema_version').fetchone()[0], database.SCHEMA_VERSION)
        finally:
            c.close()
        self.assertEqual([x[0] for x in self._stiri(cale)], ['stirile-zilei'])
        dupa = self._tot(cale, fara=('sabloane_stiri', 'schema_version'))
        self.assertEqual(dupa, {t: r for t, r in inainte.items() if t != 'schema_version'}, 'nicio alta tabela nu s-a schimbat')
        self.assertEqual(_forma(cale, 'sabloane_stiri'), _forma(self.db, 'sabloane_stiri'))

    def test_a_doua_rulare_nu_schimba_nimic(self):
        import database
        cale = self._baza_v50()
        self._ruleaza_pe(cale, database.run_migrations)
        dupa_prima = self._tot(cale)
        self._ruleaza_pe(cale, database.run_migrations)
        self._ruleaza_pe(cale, database.migrate_v50_to_v51)
        self.assertEqual(self._tot(cale), dupa_prima)

    def test_self_heal_cu_versiunea_51_si_tabela_lipsa(self):
        # Un db-upload al unei baze de dinainte de v51 peste o baza la v51.
        import database
        cale = self._baza_v50(versiune=51)
        self._ruleaza_pe(cale, database.run_migrations)
        self.assertEqual([x[0] for x in self._stiri(cale)], ['stirile-zilei'])
        self.assertEqual(_forma(cale, 'sabloane_stiri'), _forma(self.db, 'sabloane_stiri'))

    def test_pornirea_pune_la_loc_sablonul_sters_si_nu_atinge_ce_a_schimbat_ion(self):
        import database
        cale = self._baza_v50()
        self._ruleaza_pe(cale, database.run_migrations)
        c = sqlite3.connect(cale)
        try:
            c.execute("UPDATE sabloane_stiri SET cerinta = 'fara sport', fereastra_ore = 168 WHERE id = 'stirile-zilei'")
            c.execute("INSERT INTO sabloane_stiri (id, nume) VALUES ('mine', 'Al meu')")
            c.commit()
        finally:
            c.close()
        self._ruleaza_pe(cale, database.run_migrations)
        r = {x[0]: x for x in self._stiri(cale)}
        self.assertEqual((r['stirile-zilei'][3], r['stirile-zilei'][6]), ('fara sport', 168))
        self.assertIn('mine', r)
        c = sqlite3.connect(cale)
        try:
            c.execute("DELETE FROM sabloane_stiri WHERE id = 'stirile-zilei'")      # dupa un restore dintr-un backup fara tabela
            c.commit()
        finally:
            c.close()
        self._ruleaza_pe(cale, database.run_migrations)
        r = {x[0]: x for x in self._stiri(cale)}
        self.assertEqual(r['stirile-zilei'][1:10], ('sablon', 'Știrile zilei', '', '[]', '[]', 24, '{"tip":"zilnic","ora":"06:00"}', 1, 0))
        self.assertIn('mine', r)


class MigrareaV52(CuBazaNoua):
    """v51 -> v52: tabelele `stiri_articole` si `stiri_evidentieri` (cititorul de articole din News) si indexurile lor; aditiva, fara randuri sadite,
    nicio alta tabela nu se atinge."""

    _ruleaza_pe = MigrareaV44._ruleaza_pe
    _tot = staticmethod(MigrareaV46._tot)

    COLOANE_ARTICOLE = {'id', 'sablon', 'grup', 'sursa', 'tip_sursa', 'url', 'titlu', 'extras', 'continut', 'autor', 'publicat', 'adus', 'scor',
                        'comentarii', 'citit', 'salvat', 'rezumat', 'rezumat_la', 'rezumat_mesaj'}
    COLOANE_EVIDENTIERI = {'id', 'articol', 'text', 'inainte', 'dupa', 'nota', 'creat', 'modificat'}
    INDEXURI = {'idx_stiri_articole_sablon_citit', 'idx_stiri_articole_data', 'idx_stiri_articole_salvat', 'idx_stiri_articole_rezumat_mesaj',
                'idx_stiri_evidentieri_articol'}

    def _baza_v51(self, versiune=51):
        """Baza clasei coborata la v51 (fara cele doua tabele), cu randuri in alte tabele, ca sa se vada ca migrarea nu le atinge."""
        import shutil
        import tempfile
        cale = os.path.join(tempfile.mkdtemp(prefix='pif-v51-'), 'v51.db')
        self.addCleanup(shutil.rmtree, os.path.dirname(cale), ignore_errors=True)
        shutil.copyfile(self.db, cale)
        c = sqlite3.connect(cale)
        try:
            c.execute('DROP TRIGGER trg_stiri_citite_mesaj_sters')     # v53: triggerul sta pe `asistent_fir`, deci nu pleaca odata cu tabela
            c.execute('DROP TABLE stiri_citite')
            c.execute('DROP TABLE stiri_evidentieri')
            c.execute('DROP TABLE stiri_articole')                    # scoate si indexurile
            c.execute('UPDATE schema_version SET version = ?', (versiune,))
            c.execute("INSERT INTO proiecte (id, tip, nume, status, nr_oferta) VALUES ('p1', 'PIF', 'Vechi', 'pregatire', 'OF_26_1')")
            c.execute("INSERT INTO global_tasks (id, titlu, sfera, ora) VALUES ('g1', 'Sala', 'personal', '07:30')")
            c.execute("INSERT INTO sabloane_stiri (id, nume) VALUES ('mine', 'Al meu')")
            c.execute("INSERT INTO app_settings (key, value) VALUES ('k', 'v')")
            c.commit()
        finally:
            c.close()
        return cale

    @staticmethod
    def _indexuri(cale):
        c = sqlite3.connect(cale)
        try:
            return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'index' AND name LIKE 'idx_stiri_%'")}
        finally:
            c.close()

    @staticmethod
    def _tabele(cale):
        c = sqlite3.connect(cale)
        try:
            return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE 'stiri_%'")}
        finally:
            c.close()

    def test_baza_noua_are_tabelele_coloanele_si_indexurile(self):
        import database
        self.assertGreaterEqual(database.SCHEMA_VERSION, 52)
        self.assertEqual({c[0] for c in _forma(self.db, 'stiri_articole')[0]}, self.COLOANE_ARTICOLE)
        self.assertEqual({c[0] for c in _forma(self.db, 'stiri_evidentieri')[0]}, self.COLOANE_EVIDENTIERI)
        self.assertEqual(self._indexuri(self.db), self.INDEXURI)
        self.assertEqual(sqlite3.connect(self.db).execute('SELECT COUNT(*) FROM stiri_articole').fetchone()[0], 0, 'niciun rand sadit')
        # cheia straina a evidentierilor si unicitatea (sablon, url)
        self.assertEqual(_forma(self.db, 'stiri_evidentieri')[1], {('stiri_articole', 'articol', 'id', 'CASCADE')})
        c = sqlite3.connect(self.db)
        try:
            c.execute("INSERT INTO stiri_articole (id, sablon, sursa, tip_sursa, url, titlu, adus) VALUES ('a_1', 's', 'x', 'rss', 'u', 't', 'z')")
            with self.assertRaises(sqlite3.IntegrityError):
                c.execute("INSERT INTO stiri_articole (id, sablon, sursa, tip_sursa, url, titlu, adus) VALUES ('a_2', 's', 'x', 'rss', 'u', 't', 'z')")
        finally:
            c.rollback()
            c.close()

    def test_o_baza_v51_urca_la_v52_cu_datele_intacte(self):
        import database
        cale = self._baza_v51()
        inainte = self._tot(cale)
        self.assertEqual(self._tabele(cale), set())
        self._ruleaza_pe(cale, database.run_migrations)
        c = sqlite3.connect(cale)
        try:
            self.assertEqual(c.execute('SELECT MAX(version) FROM schema_version').fetchone()[0], database.SCHEMA_VERSION)
        finally:
            c.close()
        self.assertEqual(self._tabele(cale), {'stiri_articole', 'stiri_evidentieri', 'stiri_citite'})   # run_migrations urca pana la versiunea curenta
        self.assertEqual(self._indexuri(cale), self.INDEXURI)
        dupa = self._tot(cale, fara=('stiri_articole', 'stiri_evidentieri', 'stiri_citite', 'schema_version'))
        self.assertEqual(dupa, {t: r for t, r in inainte.items() if t != 'schema_version'}, 'nicio alta tabela nu s-a schimbat')
        for tabela in ('stiri_articole', 'stiri_evidentieri'):
            self.assertEqual(_forma(cale, tabela), _forma(self.db, tabela), tabela)
            self.assertEqual(self._tot(cale)[tabela], [], 'tabelele noi sunt goale')

    def test_migrarea_singura_nu_atinge_si_nu_sadeste_nimic(self):
        import database
        cale = self._baza_v51()
        inainte = self._tot(cale)
        self._ruleaza_pe(cale, database.migrate_v51_to_v52)
        dupa = self._tot(cale)
        self.assertEqual({t: r for t, r in dupa.items() if not t.startswith('stiri_')}, inainte)
        self.assertEqual(dupa['stiri_articole'], [])

    def test_a_doua_rulare_nu_schimba_nimic_nici_cu_randuri_in_tabele(self):
        import database
        cale = self._baza_v51()
        self._ruleaza_pe(cale, database.run_migrations)
        c = sqlite3.connect(cale)
        try:
            c.execute("INSERT INTO stiri_articole (id, sablon, sursa, tip_sursa, url, titlu, adus, citit, salvat, rezumat) "
                      "VALUES ('a_0123456789abcdef', 'mine', 'r/PLC', 'reddit', 'https://r.ro/1', 'T', '2026-12-10T08:00:00Z', '2026-12-10T09:00:00Z', "
                      "'2026-12-10T09:30:00Z', 'Rezumat')")
            c.execute("INSERT INTO stiri_evidentieri (id, articol, text, creat, modificat) VALUES ('e_0123456789ab', 'a_0123456789abcdef', 'pasaj', 'z', 'z')")
            c.commit()
        finally:
            c.close()
        dupa_prima = self._tot(cale)
        self._ruleaza_pe(cale, database.run_migrations)
        self._ruleaza_pe(cale, database.migrate_v51_to_v52)
        self.assertEqual(self._tot(cale), dupa_prima)
        self.assertEqual(len(dupa_prima['stiri_articole']), 1)

    def test_self_heal_cu_versiunea_52_si_tabelele_lipsa(self):
        # Un db-upload al unei baze de dinainte de v52 peste o baza la v52 (versiunea ramane 52, structurile lipsesc): la pornire revin, goale.
        import database
        cale = self._baza_v51(versiune=52)
        self.assertEqual(self._tabele(cale), set())
        self._ruleaza_pe(cale, database.run_migrations)
        self.assertEqual(self._tabele(cale), {'stiri_articole', 'stiri_evidentieri', 'stiri_citite'})   # run_migrations urca pana la versiunea curenta
        self.assertEqual(self._indexuri(cale), self.INDEXURI)
        self.assertEqual(_forma(cale, 'stiri_articole'), _forma(self.db, 'stiri_articole'))
        self.assertEqual(_forma(cale, 'stiri_evidentieri'), _forma(self.db, 'stiri_evidentieri'))

    def test_self_heal_pune_la_loc_un_index_sters_fara_sa_atinga_randurile(self):
        import database
        cale = self._baza_v51()
        self._ruleaza_pe(cale, database.run_migrations)
        c = sqlite3.connect(cale)
        try:
            c.execute("INSERT INTO stiri_articole (id, sablon, sursa, tip_sursa, url, titlu, adus) VALUES ('a_0123456789abcdef', 's', 'x', 'rss', 'u', 't', 'z')")
            c.execute('DROP INDEX idx_stiri_articole_data')
            c.commit()
        finally:
            c.close()
        self._ruleaza_pe(cale, database.run_migrations)
        self.assertEqual(self._indexuri(cale), self.INDEXURI)
        self.assertEqual(len(self._tot(cale)['stiri_articole']), 1)

    def test_baza_noua_a_doua_pornire_are_aceeasi_schema(self):
        # init_db + run_migrations de doua ori pe o baza goala: aceeasi forma (capcana v19 din comentariul lui init_db).
        import banc
        import database
        import shutil
        import tempfile
        d = tempfile.mkdtemp(prefix='pif-v52-')
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        cale = os.path.join(d, 'noua.db')
        banc.schema_noua(cale)
        inainte = (_forma(cale, 'stiri_articole'), _forma(cale, 'stiri_evidentieri'), self._indexuri(cale))
        self._ruleaza_pe(cale, database.init_db)
        self.assertEqual((_forma(cale, 'stiri_articole'), _forma(cale, 'stiri_evidentieri'), self._indexuri(cale)), inainte)


class MigrareaV53(CuBazaNoua):
    """v52 -> v53: tabela `stiri_citite` (stirile citite din rezultatele zilnice) si triggerul care o curata cand firul asistentului taie un mesaj;
    aditiva, fara randuri sadite, nicio alta tabela nu se atinge."""

    _ruleaza_pe = MigrareaV44._ruleaza_pe
    _tot = staticmethod(MigrareaV46._tot)

    COLOANE = {('rezultat', 'TEXT', 1, None, 1), ('cheie', 'TEXT', 1, None, 2), ('la', 'TEXT', 1, None, 0)}
    TRIGGER = 'trg_stiri_citite_mesaj_sters'

    def _baza_v52(self, versiune=52):
        """Baza clasei coborata la v52 (fara `stiri_citite` si fara triggerul ei), cu randuri in alte tabele, ca sa se vada ca migrarea nu le atinge."""
        import shutil
        import tempfile
        cale = os.path.join(tempfile.mkdtemp(prefix='pif-v52-'), 'v52.db')
        self.addCleanup(shutil.rmtree, os.path.dirname(cale), ignore_errors=True)
        shutil.copyfile(self.db, cale)
        c = sqlite3.connect(cale)
        try:
            c.execute('DROP TRIGGER %s' % self.TRIGGER)
            c.execute('DROP TABLE stiri_citite')
            c.execute('UPDATE schema_version SET version = ?', (versiune,))
            c.execute("INSERT INTO proiecte (id, tip, nume, status, nr_oferta) VALUES ('p1', 'PIF', 'Vechi', 'pregatire', 'OF_26_1')")
            c.execute("INSERT INTO sabloane_stiri (id, nume) VALUES ('mine', 'Al meu')")
            c.execute("INSERT INTO stiri_articole (id, sablon, sursa, tip_sursa, url, titlu, adus, salvat) "
                      "VALUES ('a_0123456789abcdef', 'mine', 'r/PLC', 'reddit', 'https://r.ro/1', 'T', '2026-12-10T08:00:00Z', '2026-12-10T09:30:00Z')")
            c.execute("INSERT INTO asistent_fir (id, ts, cine, tip, loc, rev, rand) VALUES ('m_0123456789ab', '2026-12-10T08:00:00Z', 'asistent', 'rezultat', "
                      "'activitate', 1, '{\"loc\":\"activitate\"}')")
            c.commit()
        finally:
            c.close()
        return cale

    @staticmethod
    def _obiecte(cale):
        c = sqlite3.connect(cale)
        try:
            return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE name = 'stiri_citite' OR name LIKE 'trg_stiri_%'")}
        finally:
            c.close()

    def test_baza_noua_are_tabela_cheia_si_triggerul(self):
        import database
        self.assertGreaterEqual(database.SCHEMA_VERSION, 53)
        coloane, chei = _forma(self.db, 'stiri_citite')
        self.assertEqual({(c[0], c[1], c[2], c[3], c[4]) for c in coloane}, self.COLOANE)
        self.assertEqual(chei, set(), 'fara cheie straina spre asistent_fir: un backup restaurat poate purta mesaje taiate intre timp')
        self.assertEqual(self._obiecte(self.db), {'stiri_citite', self.TRIGGER})
        self.assertEqual(sqlite3.connect(self.db).execute('SELECT COUNT(*) FROM stiri_citite').fetchone()[0], 0, 'niciun rand sadit')

    def test_o_baza_v52_urca_la_v53_cu_datele_intacte(self):
        import database
        cale = self._baza_v52()
        inainte = self._tot(cale)
        self.assertEqual(self._obiecte(cale), set())
        self._ruleaza_pe(cale, database.run_migrations)
        c = sqlite3.connect(cale)
        try:
            self.assertEqual(c.execute('SELECT MAX(version) FROM schema_version').fetchone()[0], database.SCHEMA_VERSION)
        finally:
            c.close()
        self.assertEqual(self._obiecte(cale), {'stiri_citite', self.TRIGGER})
        self.assertEqual(_forma(cale, 'stiri_citite'), _forma(self.db, 'stiri_citite'))
        dupa = self._tot(cale, fara=('stiri_citite', 'schema_version'))
        self.assertEqual(dupa, {t: r for t, r in inainte.items() if t != 'schema_version'}, 'nicio alta tabela nu s-a schimbat')
        self.assertEqual(self._tot(cale)['stiri_citite'], [], 'tabela noua e goala')

    def test_migrarea_singura_nu_atinge_si_nu_sadeste_nimic(self):
        import database
        cale = self._baza_v52()
        inainte = self._tot(cale)
        self._ruleaza_pe(cale, database.migrate_v52_to_v53)
        dupa = self._tot(cale)
        self.assertEqual({t: r for t, r in dupa.items() if t != 'stiri_citite'}, inainte)
        self.assertEqual(dupa['stiri_citite'], [])

    def test_a_doua_rulare_nu_schimba_nimic_nici_cu_randuri_in_tabela(self):
        import database
        cale = self._baza_v52()
        self._ruleaza_pe(cale, database.run_migrations)
        c = sqlite3.connect(cale)
        try:
            c.execute("INSERT INTO stiri_citite (rezultat, cheie, la) VALUES ('m_0123456789ab', 'top-5/0123456789ab', '2026-12-11T07:00:00Z')")
            c.commit()
        finally:
            c.close()
        dupa_prima = self._tot(cale)
        self._ruleaza_pe(cale, database.run_migrations)
        self._ruleaza_pe(cale, database.migrate_v52_to_v53)
        self.assertEqual(self._tot(cale), dupa_prima)
        self.assertEqual(len(dupa_prima['stiri_citite']), 1)

    def test_triggerul_sterge_stirile_citite_ale_mesajului_taiat_si_numai_pe_ale_lui(self):
        import database
        cale = self._baza_v52()
        self._ruleaza_pe(cale, database.run_migrations)
        c = sqlite3.connect(cale)
        try:
            c.execute("INSERT INTO asistent_fir (id, ts, cine, tip, rand) VALUES ('m_ffffffffffff', '2026-12-10T08:00:00Z', 'asistent', 'rezultat', '{}')")
            c.executemany("INSERT INTO stiri_citite (rezultat, cheie, la) VALUES (?, ?, 'z')",
                          [('m_0123456789ab', 'a/1'), ('m_0123456789ab', 'a/2'), ('m_ffffffffffff', 'a/1')])
            c.execute("DELETE FROM asistent_fir WHERE id = 'm_0123456789ab'")
            self.assertEqual(c.execute('SELECT rezultat, cheie FROM stiri_citite').fetchall(), [('m_ffffffffffff', 'a/1')])
        finally:
            c.rollback()
            c.close()

    def test_self_heal_cu_versiunea_53_si_tabela_lipsa(self):
        # Un db-upload al unei baze de dinainte de v53 peste o baza la v53 (versiunea ramane 53, structurile lipsesc): la pornire revin, goale.
        import database
        cale = self._baza_v52(versiune=53)
        self.assertEqual(self._obiecte(cale), set())
        self._ruleaza_pe(cale, database.run_migrations)
        self.assertEqual(self._obiecte(cale), {'stiri_citite', self.TRIGGER})
        self.assertEqual(_forma(cale, 'stiri_citite'), _forma(self.db, 'stiri_citite'))

    def test_self_heal_pune_la_loc_triggerul_sters_fara_sa_atinga_randurile(self):
        import database
        cale = self._baza_v52()
        self._ruleaza_pe(cale, database.run_migrations)
        c = sqlite3.connect(cale)
        try:
            c.execute("INSERT INTO stiri_citite (rezultat, cheie, la) VALUES ('m_0123456789ab', 'a/1', 'z')")
            c.execute('DROP TRIGGER %s' % self.TRIGGER)
            c.commit()
        finally:
            c.close()
        self._ruleaza_pe(cale, database.run_migrations)
        self.assertEqual(self._obiecte(cale), {'stiri_citite', self.TRIGGER})
        self.assertEqual(len(self._tot(cale)['stiri_citite']), 1)

    def test_baza_noua_a_doua_pornire_are_aceeasi_schema(self):
        # init_db + run_migrations de doua ori pe o baza goala: aceeasi forma (capcana v19 din comentariul lui init_db).
        import banc
        import database
        import shutil
        import tempfile
        d = tempfile.mkdtemp(prefix='pif-v53-')
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        cale = os.path.join(d, 'noua.db')
        banc.schema_noua(cale)
        inainte = (_forma(cale, 'stiri_citite'), self._obiecte(cale))
        self._ruleaza_pe(cale, database.init_db)
        self.assertEqual((_forma(cale, 'stiri_citite'), self._obiecte(cale)), inainte)


class MigrareaV54(CuBazaNoua):
    """v53 -> v54: tabela `marcaje` (marcaje generice: notele fixate din vault si, mai tarziu, alte tipuri); aditiva, fara randuri sadite,
    nicio alta tabela nu se atinge."""

    _ruleaza_pe = MigrareaV44._ruleaza_pe
    _tot = staticmethod(MigrareaV46._tot)

    COLOANE = {('tip', 'TEXT', 1, None, 1), ('cheie', 'TEXT', 1, None, 2), ('la', 'TEXT', 1, None, 0), ('date', 'TEXT', 0, None, 0)}

    def _baza_v53(self, versiune=53):
        """Baza clasei coborata la v53 (fara `marcaje`), cu randuri in alte tabele, ca sa se vada ca migrarea nu le atinge."""
        import shutil
        import tempfile
        cale = os.path.join(tempfile.mkdtemp(prefix='pif-v53-'), 'v53.db')
        self.addCleanup(shutil.rmtree, os.path.dirname(cale), ignore_errors=True)
        shutil.copyfile(self.db, cale)
        c = sqlite3.connect(cale)
        try:
            c.execute('DROP TABLE marcaje')
            c.execute('UPDATE schema_version SET version = ?', (versiune,))
            c.execute("INSERT INTO proiecte (id, tip, nume, status, nr_oferta) VALUES ('p1', 'PIF', 'Vechi', 'pregatire', 'OF_26_1')")
            c.execute("INSERT INTO sabloane_stiri (id, nume) VALUES ('mine', 'Al meu')")
            c.execute("INSERT INTO asistent_fir (id, ts, cine, tip, loc, rev, rand) VALUES ('m_0123456789ab', '2026-12-10T08:00:00Z', 'asistent', 'rezultat', "
                      "'activitate', 1, '{\"loc\":\"activitate\"}')")
            c.execute("INSERT INTO stiri_citite (rezultat, cheie, la) VALUES ('m_0123456789ab', 'top-5/0123456789ab', '2026-12-11T07:00:00Z')")
            c.commit()
        finally:
            c.close()
        return cale

    @staticmethod
    def _tabele(cale):
        c = sqlite3.connect(cale)
        try:
            return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'marcaje'")}
        finally:
            c.close()

    def test_baza_noua_are_tabela_cu_cheia_primara_pe_tip_si_cheie(self):
        import database
        self.assertGreaterEqual(database.SCHEMA_VERSION, 54)
        coloane, chei = _forma(self.db, 'marcaje')
        self.assertEqual({(c[0], c[1], c[2], c[3], c[4]) for c in coloane}, self.COLOANE)
        self.assertEqual(chei, set(), 'fara chei straine: o cheie e o cale de vault, nu un rand din alta tabela')
        c = sqlite3.connect(self.db)
        try:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM marcaje').fetchone()[0], 0, 'niciun rand sadit')
            self.assertIn('WITHOUT ROWID', c.execute("SELECT sql FROM sqlite_master WHERE name = 'marcaje'").fetchone()[0])
        finally:
            c.close()

    def test_o_baza_v53_urca_la_v54_cu_datele_intacte(self):
        import database
        cale = self._baza_v53()
        inainte = self._tot(cale)
        self.assertEqual(self._tabele(cale), set())
        self._ruleaza_pe(cale, database.run_migrations)
        c = sqlite3.connect(cale)
        try:
            self.assertEqual(c.execute('SELECT MAX(version) FROM schema_version').fetchone()[0], database.SCHEMA_VERSION)
        finally:
            c.close()
        self.assertEqual(self._tabele(cale), {'marcaje'})
        self.assertEqual(_forma(cale, 'marcaje'), _forma(self.db, 'marcaje'))
        dupa = self._tot(cale, fara=('marcaje', 'schema_version'))
        self.assertEqual(dupa, {t: r for t, r in inainte.items() if t != 'schema_version'}, 'nicio alta tabela nu s-a schimbat')
        self.assertEqual(self._tot(cale)['marcaje'], [], 'tabela noua e goala')

    def test_migrarea_singura_nu_atinge_si_nu_sadeste_nimic(self):
        import database
        cale = self._baza_v53()
        inainte = self._tot(cale)
        self._ruleaza_pe(cale, database.migrate_v53_to_v54)
        dupa = self._tot(cale)
        self.assertEqual({t: r for t, r in dupa.items() if t != 'marcaje'}, inainte)
        self.assertEqual(dupa['marcaje'], [])

    def test_a_doua_rulare_nu_schimba_nimic_nici_cu_randuri_in_tabela(self):
        import database
        cale = self._baza_v53()
        self._ruleaza_pe(cale, database.run_migrations)
        c = sqlite3.connect(cale)
        try:
            c.execute("INSERT INTO marcaje (tip, cheie, la, date) VALUES ('vault-pin', 'wiki/job/a.md', '2026-12-11T09:00:00.123Z', '{\"ordine\":1}')")
            c.commit()
        finally:
            c.close()
        dupa_prima = self._tot(cale)
        self._ruleaza_pe(cale, database.run_migrations)
        self._ruleaza_pe(cale, database.migrate_v53_to_v54)
        self.assertEqual(self._tot(cale), dupa_prima)
        self.assertEqual(len(dupa_prima['marcaje']), 1)

    def test_self_heal_cu_versiunea_54_si_tabela_lipsa(self):
        # Un db-upload al unei baze de dinainte de v54 peste o baza la v54 (versiunea ramane 54, tabela lipseste): la pornire revine, goala.
        import database
        cale = self._baza_v53(versiune=54)
        self.assertEqual(self._tabele(cale), set())
        self._ruleaza_pe(cale, database.run_migrations)
        self.assertEqual(self._tabele(cale), {'marcaje'})
        self.assertEqual(_forma(cale, 'marcaje'), _forma(self.db, 'marcaje'))

    def test_baza_noua_a_doua_pornire_are_aceeasi_schema(self):
        # init_db + run_migrations de doua ori pe o baza goala: aceeasi forma (capcana v19 din comentariul lui init_db).
        import banc
        import database
        import shutil
        import tempfile
        d = tempfile.mkdtemp(prefix='pif-v54-')
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        cale = os.path.join(d, 'noua.db')
        banc.schema_noua(cale)
        inainte = _forma(cale, 'marcaje')
        self._ruleaza_pe(cale, database.init_db)
        self.assertEqual(_forma(cale, 'marcaje'), inainte)


class CheileFaraCodPleaca(CuBazaNoua):
    """v42 (Ion, 2026-10-03, „Fă cele 6 puncte"): din `app_settings` pleaca `push_*`,
    `plan_departament_url`, `ics_feed_key` si `fault_data_rev`; orice alta cheie ramane."""

    PLEACA = ('push_vapid_private', 'push_sub_telefon', 'plan_departament_url', 'ics_feed_key',
              'fault_data_rev')
    RAMAN = ('obsidian_vault_path', 'pushover', 'debrief_abc', 'push')

    def _chei(self):
        c = sqlite3.connect(self.db)
        try:
            return {r[0] for r in c.execute('SELECT key FROM app_settings')}
        finally:
            c.close()

    def test_se_sterg_doar_cheile_fara_cod(self):
        import database
        c = sqlite3.connect(self.db)
        try:
            c.executemany("INSERT OR REPLACE INTO app_settings (key, value, updated_at) "
                          "VALUES (?, 'x', '')", [(k,) for k in self.PLEACA + self.RAMAN])
            c.commit()
        finally:
            c.close()
        database.migrate_v41_to_v42()
        chei = self._chei()
        self.assertEqual(chei & set(self.PLEACA), set())
        # `pushover` si `push` nu incep cu `push_`: LIKE-ul are `_` scapat, nu „orice caracter".
        self.assertTrue(set(self.RAMAN) <= chei, set(self.RAMAN) - chei)

    def test_a_doua_rulare_nu_strica_nimic(self):
        import database
        database.migrate_v41_to_v42()
        inainte = self._chei()
        database.migrate_v41_to_v42()
        self.assertEqual(self._chei(), inainte)


if __name__ == '__main__':
    unittest.main()
