import sqlite3
import os
import logging
import re
from datetime import datetime, timezone

from labels import PROJECT_STATUSES, TASK_STATUSES

logger = logging.getLogger('pif_dashboard')

# PIF_DB_PATH permite rularea pe o baza de unica folosinta (vezi scripts/smoke_ui.py,
# care porneste aplicatia pe o copie ca sa nu atinga baza de lucru). Neselectat =
# baza normala, langa cod.
DATABASE_PATH = os.environ.get('PIF_DB_PATH') or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), 'pif_dashboard.db')

def get_db(check_same_thread=True):
    # `check_same_thread=False` doar pentru conexiunea unui flux SSE, care poate fi inchisa dintr-un alt fir decat cel care a deschis-o
    # (fluxul o foloseste intr-un singur fir odata, deci nu exista acces concurent).
    conn = sqlite3.connect(DATABASE_PATH, check_same_thread=check_same_thread)
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('PRAGMA synchronous=NORMAL')
    conn.execute('PRAGMA foreign_keys=ON')
    conn.row_factory = sqlite3.Row
    # Track the connection on the Flask request context so close_db can close
    # any that a handler forgot to close. Explicit conn.close() in handlers
    # still works — closing an already-closed connection is a harmless no-op.
    try:
        from flask import g, has_app_context
        if has_app_context():
            conns = getattr(g, '_db_conns', None)
            if conns is None:
                conns = []
                g._db_conns = conns
            conns.append(conn)
    except Exception:
        pass
    return conn

def close_db(exc=None):
    """Teardown safety net — close any request connections left open."""
    try:
        from flask import g
        conns = getattr(g, '_db_conns', None)
        if conns:
            for c in conns:
                try:
                    c.close()
                except Exception:
                    pass
            g._db_conns = []
    except Exception:
        pass

# ============ PHASE 2c: DATABASE MIGRATIONS ============
# Schema version history:
# v1: Initial schema (proiecte, tasks, checklist_pif, jurnal, timer_sessions, atasamente, global_tasks)
# v5: Added checklist_categorii table (per-project dynamic categories for checklist_pif)
#     + nullable categorie_id column on checklist_pif
# v2: Added clienti, echipamente, project_templates tables
# v3: Added ordine to tasks, notify_on_complete/deadline to proiecte
# v4: Added budget_state, budget_audit tables for Budget Tracker
# v10: Added fault_codes table (drive fault/alarm/warning codes from manuals)
# v11: Added global_task_sessions table (timer for daily/global tasks)
# v12: Dropped redundant indexes + orphan tables (audit_log, parametri_std),
#      added prune_budget_audit trigger (cap 5000 rows/user)
# v20: Dropped Budget Tracker tables (budget_state, budget_audit)
# v21: Added data_planificata + ordine_agenda to tasks & global_tasks
#      (Home "Astazi" daily planner board)
# v22: Dropped timer & jurnal features (jurnal, timer_sessions,
#      global_task_sessions) — orele se ponteaza in e100, jurnalul in observatii
# v28: Dropped parametri_master, fault_codes, echipamente, atasamente —
#      restrangere de scop la organizare/monitorizare de proiecte. Parametrii si
#      fault-urile se iau din manual (trasabilitate la sursa), backup-urile de
#      drive stau brute in vault unde le citeste skill-ul drive-backup.

# v29: datele calendaristice sunt normalizate la ISO, iar intrarea e pazita de
#      utils.norm_date() — nu mai stocam o data pe care nu o putem citi.
# v30: perioadele au faza (pregatire/implementare), independenta de locatie.
#      Deadline-ul de proiect a plecat: 2 din 18 completate, niciodata folosit
#      la o decizie. Ce se stie cu adevarat sunt cele doua perioade.
# v31: proiectele au doua statusuri — „pregatire" si „finalizat". „in_asteptare",
#      „blocat" si „anulat" erau definite in cod si nefolosite de niciun rand.
# v32: scos `tasks.faza` — gruparea pe faze din Gantt exista in cod, dar niciun
#      formular nu putea completa campul, deci nu s-a executat niciodata.
# v33: taskul are O SINGURA data (`data_scadenta`). `data_planificata` a plecat:
#      din 37 de taskuri, 6 aveau ambele si egale, 3 diferite cu exact o zi.
# v34: taskul are doar facut/nefacut. `prioritate` a plecat (era saturata: 54% si
#      80% „urgent"), iar statusul se restrange la to_do/done — restul valorilor
#      erau in selector, dar pe zero randuri.
# v35: `proiecte.data_finalizare` — perioadele unui proiect inchis se taie la ziua
#      INCHIDERII, nu la ziua de azi.
# v36: scoase `pm` (4/18, folosit ca notita), `nr_contract` (1/18) si
#      `data_incepere` (5/18, dubla prima perioada). Inceputul proiectului se
#      calculeaza din perioade.
# v37: `calcule` — calculele din Calculator atasate unui proiect. Pana acum
#      calculul era efemer: il faceai pe teren, apoi il retastai in debrief si
#      in PV. Intrarile, rezultatele si verdictele se salveaza INGHETATE (JSON),
#      nu recalculate la citire: e consemnarea a ce s-a decis in ziua aia, si nu
#      are voie sa se schimbe daca formula sau pragul se modifica ulterior.
# v38: `global_tasks.sfera` ('munca'|'personal') — taskurile personale stau in
#      ACEEASI tabela, separate printr-un discriminator, nu intr-o tabela noua
#      (ar fi dublat recurenta, subtaskurile si CRUD-ul). Orice interogare pe
#      global_tasks isi declara sfera explicit; lipsa parametrului = 'munca'
#      (fail-closed: personalul nu se poate scurge in suprafetele de munca).
# v41: `global_tasks.ora` ('HH:MM') — ora unui task, deocamdata numai pentru
#      sfera PERSONALA (Ion, 2026-08-17: „imi trebuie si ora sa pot seta pentru
#      taskuri, pana cand doar pentru cele personale"). Coloana e pe tabela
#      intreaga, ca `sfera`: gardul e la SCRIERE, in interfata, nu in schema —
#      asa, extinderea la taskurile de munca e o schimbare de interfata, nu o a
#      doua migrare. `tasks` (taskurile de proiect) NU primeste coloana: acolo
#      n-a fost cerut, si o coloana fara consumator arata ca o unealta gata de
#      folosit.
#      DE CE O COLOANA, si nu ora in `data_scadenta`: toata aplicatia citeste
#      data cu `.slice(0, 10)` si compara zile ca text („restant" = `zi < today`).
#      O data-cu-ora ar trece prin fiecare din comparatiile alea si le-ar strica
#      pe cele care taie exact 10 caractere.
# v44: etapa 3 din Torqa — taskuri ancorate de o perioada (`tasks.implementare_id`,
#      `decalaj_zile`), `recurenta_baza` pe tasks si global_tasks, tabelele `sabloane`
#      (sabloane de lucrare) si `stari_proiect` (jurnalul starii proiectului). Decizia:
#      docs/decizii/2026-10-15-etapa3-ancore-sabloane-stari.md.
# v45: `proiecte.nr_oferta` — oferta dupa care s-a dat comanda (`OF_26_03018`), separat de
#      `nr_comanda` (PO). Completata o singura data, la migrare, din primul `OF_..` gasit in
#      `nr_comanda`; `nr_comanda` ramane neschimbat. Decizia:
#      docs/decizii/2026-10-26-nr-oferta.md.
# v46: tabela `liste` — listele de taskuri globale ale lui Ion (Munca, Personal si cele create
#      din Torqa, ex. „Casa"). `global_tasks.sfera` ramane coloana care leaga un task de lista
#      lui: valoarea e acum `liste.id`, nu doar 'munca'|'personal'. Cele doua liste vechi sunt
#      randuri fixe. Decizia: docs/decizii/2026-10-26-liste.md.
# v47: `implementari.srp_activitate_id`, `srp_sincron_start`, `srp_sincron_end` — etapa din Gantt-ul
#      SRP la care se sincronizeaza perioada si BAZA ei (intervalul convenit la ultima sincronizare),
#      pentru sincronizarea in trei cai (blueprints/echipa.py). Nullable, fara valoare implicita;
#      migrarea doar adauga coloanele, nu completeaza nimic. Decizia: docs/decizii/2026-11-18-gantt-srp.md
#      (amendamente).
# v48: statusurile se impun in baza (E-015). Triggere BEFORE INSERT / UPDATE OF status pe
#      `proiecte` (`pregatire`|`finalizat`), `tasks` si `global_tasks` (`to_do`|`done`) refuza orice
#      alta valoare, inclusiv NULL. Randurile existente cu chei vechi sau necunoscute se strang intai
#      in vocabular (`impune_statusurile`), la migrare si la fiecare pornire (o baza veche urcata cu
#      db-upload). Vocabularul sta in `labels.py` (PROJECT_STATUSES, TASK_STATUSES).
# v49: firul asistentului intra in baza (tabela `asistent_fir`, etapa 4 din planul Torq). Inainte statea in
#      `uploads/asistent/fir.jsonl`, rescris intreg sub o blocare globala la fiecare schimbare. Migrarea doar CREEAZA tabela si
#      indexurile (aditiva, idempotenta, fara nicio coloana in alte tabele); importul fisierului vechi nu e un pas de schema,
#      ci o functie de pornire (`blueprints.asistent.importa_fir_vechi`). Decizia: docs/decizii/2026-11-29-fir-sqlite.md.
# v50: `asistent_fir.loc` (+ indexul `idx_asistent_fir_loc`): UNDE se arata un mesaj in Torqa (`chat`, `lucru`, `activitate`, `sistem`,
#      `idei`), hotarat de server la fiecare scriere (blueprints/asistent_loc.py). Aditiva: o coloana NULL-abila adaugata la capat; randurile
#      existente se completeaza o singura data, in ordinea firului, tot de `asigura_asistent_fir` (idempotent: un rand cu `loc` nu se
#      mai atinge). Decizia: docs/decizii/2026-11-22-asistent-in-torqa.md, sectiunea v1.14.
# v51: tabela `sabloane_stiri` (sabloanele paginii News din Torqa si cererile lui Torq: ce vrea Ion sa afle, sursele, sectiunile, fereastra,
#      programul si starea ultimei rulari) cu un singur rand sadit, `stirile-zilei` (sistem, zilnic 06:00). Aditiva si idempotenta
#      (`CREATE TABLE IF NOT EXISTS` si `INSERT OR IGNORE`): nu atinge nicio alta tabela; numele `sabloane` e deja al sabloanelor de lucrare
#      (v44). Decizia: docs/decizii/2026-12-10-sabloane-stiri.md.
# v52: cititorul de articole din News: tabelele `stiri_articole` (itemii adunati de rulant pentru un sablon: citit, salvat, rezumat) si
#      `stiri_evidentieri` (pasajele marcate de Ion, cu nota). Aditiva si idempotenta (`CREATE TABLE/INDEX IF NOT EXISTS`): nicio alta tabela
#      nu se atinge. Decizia: docs/decizii/2026-12-10-reader-articole.md.
# v53: tabela `stiri_citite` (ce stiri dintr-un rezultat al sablonului zilnic a citit Ion: o stire = (`rezultat`, `cheie`), cheia o face Torqa),
#      ca telefonul si PC-ul sa vada aceeasi „editie de azi”. Aditiva si idempotenta (`CREATE TABLE/TRIGGER IF NOT EXISTS`): nicio alta tabela
#      nu se atinge. Decizia: docs/decizii/2026-12-11-stiri-citite.md.
# v54: tabela `marcaje` (tip, cheie, la, date): marcaje generice pe care Ion le vrea la fel pe telefon si pe PC; primul tip e `vault-pin` (notele
#      fixate in cititorul de vault). Aditiva si idempotenta (`CREATE TABLE IF NOT EXISTS`): nicio alta tabela nu se atinge si nu se insereaza niciun
#      rand. Decizia: docs/decizii/2026-12-11-marcaje-generice.md.
SCHEMA_VERSION = 54

# Coloanele v47 ale `implementari` (sincronizarea cu Gantt-ul SRP); migrarea si self-heal-ul le citesc de aici.
COLOANE_SRP = ('srp_activitate_id', 'srp_sincron_start', 'srp_sincron_end')

# v48 (E-015): ce status are voie sa stea in fiecare tabela. Tuplurile vin din `labels.py`, ca
# vocabularul sa fie scris o singura data; triggerele se construiesc din ele.
TABELE_STATUS = (('proiecte', PROJECT_STATUSES), ('tasks', TASK_STATUSES), ('global_tasks', TASK_STATUSES))


def _sql_triggere_status():
    """DDL-ul celor sase triggere (INSERT si UPDATE OF status, pe fiecare tabela). Un CHECK nu se
    poate adauga cu ALTER TABLE in SQLite, iar reconstruirea tabelelor ar atinge cheile straine si
    cascada; triggerele dau aceeasi garantie fara sa mute niciun rand."""
    ddl = []
    for tabela, permise in TABELE_STATUS:
        lista = ', '.join("'%s'" % v for v in permise)
        mesaj = 'status invalid in %s: permise %s' % (tabela, ', '.join(permise))
        for cand, eveniment in (('insert', 'INSERT'), ('update', 'UPDATE OF status')):
            ddl.append(
                f"CREATE TRIGGER IF NOT EXISTS status_{tabela}_{cand} BEFORE {eveniment} ON {tabela} "
                f"WHEN NEW.status IS NULL OR NEW.status NOT IN ({lista}) "
                f"BEGIN SELECT RAISE(ABORT, '{mesaj}'); END")
    return ddl


def impune_statusurile(conn):
    """Strange statusurile din afara vocabularului si pune triggerele. Idempotenta: pe o baza
    curata nu schimba niciun rand. Intoarce {tabela: randuri schimbate}.

    Regula de strangere e a lui `labels.py`: la proiecte doar `finalizat` ramane `finalizat`, restul
    (chei vechi, necunoscute, NULL) devine `pregatire`, iar `data_finalizare` se goleste (invariantul
    3); la taskuri `done`/`finalizat` devin `done`, restul `to_do`."""
    schimbate = {}
    tabele = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for tabela, permise in TABELE_STATUS:
        if tabela not in tabele:
            continue
        semne = ', '.join('?' * len(permise))
        conditie = f'status IS NULL OR status NOT IN ({semne})'
        vechi = conn.execute(f'SELECT status, COUNT(*) FROM {tabela} WHERE {conditie} GROUP BY status',
                             permise).fetchall()
        if not vechi:
            continue
        if tabela == 'proiecte':
            conn.execute(f"UPDATE proiecte SET data_finalizare = '' WHERE ({conditie}) "
                         "AND COALESCE(status, '') != 'finalizat'", permise)
            conn.execute(f"UPDATE proiecte SET status = CASE WHEN status = 'finalizat' THEN 'finalizat' "
                         f"ELSE 'pregatire' END WHERE {conditie}", permise)
        else:
            conn.execute(f"UPDATE {tabela} SET status = CASE WHEN status IN ('done', 'finalizat') "
                         f"THEN 'done' ELSE 'to_do' END WHERE {conditie}", permise)
        schimbate[tabela] = sum(n for _, n in vechi)
        logger.warning("Statusuri stranse in %s: %s", tabela, {s: n for s, n in vechi})
    for ddl in _sql_triggere_status():
        conn.execute(ddl)
    return schimbate

# DDL-ul celor doua tabele noi din v44 sta intr-un singur loc: il folosesc si `init_db()`, si
# `migrate_v43_to_v44()`; scris de doua ori, cele doua s-ar putea abate si schema ar diferi intre
# prima pornire si a doua (vezi teste/test_migrari.py).
SQL_SABLOANE = '''
    CREATE TABLE IF NOT EXISTS sabloane (
        id TEXT PRIMARY KEY,
        nume TEXT NOT NULL,
        continut TEXT NOT NULL,
        created_at TEXT,
        updated_at TEXT
    )
'''
SQL_STARI_PROIECT = '''
    CREATE TABLE IF NOT EXISTS stari_proiect (
        id TEXT PRIMARY KEY,
        proiect_id TEXT NOT NULL,
        stare TEXT NOT NULL,
        facut TEXT,
        blocaje TEXT,
        urmator TEXT,
        data TEXT NOT NULL,
        implementare_id TEXT,
        created_at TEXT,
        FOREIGN KEY (proiect_id) REFERENCES proiecte(id) ON DELETE CASCADE,
        FOREIGN KEY (implementare_id) REFERENCES implementari(id) ON DELETE SET NULL
    )
'''
SQL_STARI_PROIECT_INDEX = (
    'CREATE INDEX IF NOT EXISTS idx_stari_proiect_proiect_data ON stari_proiect(proiect_id, data)')

# v46: DDL-ul `liste` sta intr-un singur loc (il folosesc `init_db()` si `migrate_v45_to_v46()`), ca
# la SQL_SABLOANE. `culoare`: '#rrggbb' sau NULL = culoarea implicita a temei Torqa.
SQL_LISTE = '''
    CREATE TABLE IF NOT EXISTS liste (
        id TEXT PRIMARY KEY,
        nume TEXT NOT NULL,
        iconita TEXT NOT NULL,
        culoare TEXT,
        ordine INTEGER NOT NULL DEFAULT 0,
        fixa INTEGER NOT NULL DEFAULT 0,
        created_at TEXT,
        updated_at TEXT
    )
'''
# Listele fixe: (id, nume, iconita, ordine). Nu se sterg si nu-si schimba numele; iconita si
# culoarea li se pot schimba. Id-urile sunt valorile `sfera` de dinainte de v46.
LISTE_FIXE = (
    ('munca', 'Muncă', 'work', 0),
    ('personal', 'Personal', 'person', 1),
)


# v49: firul asistentului (blueprints/asistent_fir.py). Un rand = un mesaj. `rand` e documentul JSON al mesajului, fara `rev`
# (care sta in coloana lui, sursa unica); coloanele din jurul lui sunt DERIVATE din document, la fiecare scriere, doar ca sa existe
# indexuri: `pos` = ordinea firului (crescatoare, nu se refoloseste), `id` = m_<hex>, `ts`, `cine`/`tip`/`stare` (mesajele lui Ion
# `nou`, ferestrele de timp, tăierea la 500), `conversatie`/`n` (idempotenta transcrierii vocale), `deschisa` = intrebare a
# asistentului fara raspuns (nu cade la plafon). `rev` = 0 doar in interiorul unei tranzactii de scriere (inainte de stampilare).
SQL_ASISTENT_FIR = '''
    CREATE TABLE IF NOT EXISTS asistent_fir (
        pos INTEGER PRIMARY KEY AUTOINCREMENT,
        id TEXT NOT NULL UNIQUE,
        ts TEXT,
        cine TEXT,
        tip TEXT,
        stare TEXT,
        conversatie TEXT,
        n INTEGER,
        deschisa INTEGER NOT NULL DEFAULT 0,
        rev INTEGER NOT NULL DEFAULT 0,
        rand TEXT NOT NULL,
        loc TEXT
    )
'''
SQL_ASISTENT_FIR_INDEXURI = (
    'CREATE INDEX IF NOT EXISTS idx_asistent_fir_rev ON asistent_fir(rev)',
    'CREATE INDEX IF NOT EXISTS idx_asistent_fir_ts ON asistent_fir(ts)',
    'CREATE INDEX IF NOT EXISTS idx_asistent_fir_cine_stare ON asistent_fir(cine, stare)',
    'CREATE INDEX IF NOT EXISTS idx_asistent_fir_conv ON asistent_fir(conversatie, n) WHERE conversatie IS NOT NULL',
    'CREATE INDEX IF NOT EXISTS idx_asistent_fir_loc ON asistent_fir(loc, pos)',      # v50: fereastra si plafonul pe fiecare loc
)


def asigura_asistent_fir(conn):
    """Creeaza tabela firului si indexurile ei daca lipsesc, adauga coloana `loc` (v50) unei tabele de dinainte de ea si completeaza `loc`
    pe randurile care nu-l au inca (idempotent; un rand cu `loc` nu se atinge, vezi `blueprints.asistent_loc.completeaza`). Il folosesc
    migrarile v48->v49 si v49->v50, `init_db`, self-heal-ul de la pornire si magazia firului, care il cheama cand baza s-a schimbat sub
    ea (db-upload). Tranzactia o inchide apelantul."""
    conn.execute(SQL_ASISTENT_FIR)
    if 'loc' not in {r[1] for r in conn.execute('PRAGMA table_info(asistent_fir)')}:
        try:
            conn.execute('ALTER TABLE asistent_fir ADD COLUMN loc TEXT')
        except sqlite3.OperationalError:                    # alt worker a adaugat-o intre PRAGMA si ALTER
            if 'loc' not in {r[1] for r in conn.execute('PRAGMA table_info(asistent_fir)')}:
                raise
    for sql in SQL_ASISTENT_FIR_INDEXURI:
        conn.execute(sql)
    from blueprints import asistent_loc
    asistent_loc.completeaza(conn)


# Lista ascunsa de sistem (fara schema noua): taskurile pe care le face sistemul, nu Ion (coada „Claude: ...", rezultatele ei,
# amanarile „Revin: rezultatul lui Claude", „Claude: executa A-NNN"). E o constanta, nu un rand din `liste`: `global_tasks.sfera`
# nu e cheie straina, deci niciun rand nu e de pus la loc dupa restore si `liste` ramane exact ce vede Ion. O accepta sfera
# taskurilor globale (`?sfera=sistem`; `?sfera=toate` le intoarce si pe ele), dar nu o intorc `GET /api/liste`, snapshot-ul pentru
# Torqa, calendarul (doar `sfera = 'munca'`) si numaratoarea `deschise`. Un task intra in ea si nu mai iese (blueprints/tasks.py).
# Decizia: docs/decizii/2026-11-22-lista-sistem.md.
LISTA_SISTEM = 'sistem'


def asigura_listele_fixe(cursor):
    """Pune la loc listele fixe care lipsesc; cele existente (cu iconita si culoarea schimbate de
    Ion) nu se ating. Idempotent. Il folosesc migrarea, self-heal-ul si restore-ul: un backup de
    dinainte de v46 goleste `liste`, iar fara cele doua randuri nicio sfera n-ar mai fi valida."""
    acum = datetime.now().isoformat()
    for id_, nume, iconita, ordine in LISTE_FIXE:
        cursor.execute(
            'INSERT OR IGNORE INTO liste (id, nume, iconita, culoare, ordine, fixa, created_at, updated_at) '
            'VALUES (?, ?, ?, NULL, ?, 1, ?, ?)', (id_, nume, iconita, ordine, acum, acum))

# v51: sabloanele de stiri (blueprints/stiri.py). `surse`, `sectiuni`, `program`, `context` si `rulare` sunt JSON in TEXT; validarea o face ruta,
# nu baza (ca la `sabloane` v44). `tip`: `sablon` | `cerere` (o cerere punctuala a lui Ion catre Torq). `sistem` = 1 doar la sablonul zilnic
# sadit de `asigura_sabloane_stiri`: nu se sterge, iar sursele si sectiunile lui vin din nota Sistem_Stiri.md din vault.
SQL_SABLOANE_STIRI = '''
    CREATE TABLE IF NOT EXISTS sabloane_stiri (
        id TEXT PRIMARY KEY,
        tip TEXT NOT NULL DEFAULT 'sablon',
        nume TEXT NOT NULL,
        cerinta TEXT NOT NULL DEFAULT '',
        surse TEXT NOT NULL DEFAULT '[]',
        sectiuni TEXT NOT NULL DEFAULT '[]',
        fereastra_ore INTEGER NOT NULL DEFAULT 24,
        program TEXT NOT NULL DEFAULT '{"tip":"manual"}',
        sistem INTEGER NOT NULL DEFAULT 0,
        ordine INTEGER NOT NULL DEFAULT 0,
        context TEXT,
        cerut_la TEXT,
        rulare TEXT NOT NULL DEFAULT '{}',
        creat TEXT,
        modificat TEXT
    )
'''
SABLON_STIRI_SISTEM = 'stirile-zilei'


def asigura_sabloane_stiri(conn):
    """Creeaza tabela `sabloane_stiri` daca lipseste si pune la loc sablonul sistem `stirile-zilei`. `INSERT OR IGNORE`: un rand existent (cu
    cerinta, fereastra sau programul schimbate de Ion) nu se atinge, deci o a doua rulare nu schimba nimic. Il folosesc migrarea v50->v51,
    `init_db` si self-heal-ul de la pornire (un restore sau un db-upload de dinainte de v51 lasa tabela fara el). Tranzactia o inchide apelantul."""
    conn.execute(SQL_SABLOANE_STIRI)
    acum = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    conn.execute(
        'INSERT OR IGNORE INTO sabloane_stiri (id, tip, nume, cerinta, surse, sectiuni, fereastra_ore, program, sistem, ordine, creat, modificat) '
        "VALUES (?, 'sablon', ?, '', '[]', '[]', 24, ?, 1, 0, ?, ?)",
        (SABLON_STIRI_SISTEM, 'Știrile zilei', '{"tip":"zilnic","ora":"06:00"}', acum, acum))


# v52: articolele paginii News (blueprints/stiri_articole.py). `sablon` nu are cheie straina: articolele salvate sau evidentiate raman si dupa
# stergerea sablonului. `id` = `a_` + 16 cifre hex din sha1(sablon + "\n" + url); datele sunt text ISO UTC cu `Z`, deci se compara ca text.
# `rezumat_mesaj` = id-ul mesajului din firul asistentului care a cerut rezumatul (`m_<hex>`; firul e alta tabela, fara cheie straina).
SQL_STIRI_ARTICOLE = '''
    CREATE TABLE IF NOT EXISTS stiri_articole (
        id TEXT PRIMARY KEY,
        sablon TEXT NOT NULL,
        grup TEXT NOT NULL DEFAULT '',
        sursa TEXT NOT NULL,
        tip_sursa TEXT NOT NULL,
        url TEXT NOT NULL,
        titlu TEXT NOT NULL,
        extras TEXT NOT NULL DEFAULT '',
        continut TEXT NOT NULL DEFAULT '',
        autor TEXT,
        publicat TEXT,
        adus TEXT NOT NULL,
        scor INTEGER,
        comentarii INTEGER,
        citit TEXT,
        salvat TEXT,
        rezumat TEXT,
        rezumat_la TEXT,
        rezumat_mesaj TEXT,
        UNIQUE (sablon, url)
    )
'''
SQL_STIRI_ARTICOLE_INDEXURI = (
    'CREATE INDEX IF NOT EXISTS idx_stiri_articole_sablon_citit ON stiri_articole(sablon, citit)',
    'CREATE INDEX IF NOT EXISTS idx_stiri_articole_data ON stiri_articole(COALESCE(publicat, adus) DESC, id DESC)',
    'CREATE INDEX IF NOT EXISTS idx_stiri_articole_salvat ON stiri_articole(salvat)',
    'CREATE INDEX IF NOT EXISTS idx_stiri_articole_rezumat_mesaj ON stiri_articole(rezumat_mesaj)',
)
SQL_STIRI_EVIDENTIERI = '''
    CREATE TABLE IF NOT EXISTS stiri_evidentieri (
        id TEXT PRIMARY KEY,
        articol TEXT NOT NULL REFERENCES stiri_articole(id) ON DELETE CASCADE,
        text TEXT NOT NULL,
        inainte TEXT NOT NULL DEFAULT '',
        dupa TEXT NOT NULL DEFAULT '',
        nota TEXT,
        creat TEXT NOT NULL,
        modificat TEXT NOT NULL
    )
'''
SQL_STIRI_EVIDENTIERI_INDEX = 'CREATE INDEX IF NOT EXISTS idx_stiri_evidentieri_articol ON stiri_evidentieri(articol)'


def asigura_stiri_articole(conn):
    """Creeaza tabelele `stiri_articole` si `stiri_evidentieri` si indexurile lor daca lipsesc. Nu pune niciun rand: o a doua rulare nu schimba nimic.
    Il folosesc migrarea v51->v52, `init_db` si self-heal-ul de la pornire (un db-upload de dinainte de v52 le lasa fara tabele; un restore dintr-un
    backup fara ele le goleste, nu le sterge). Tranzactia o inchide apelantul."""
    conn.execute(SQL_STIRI_ARTICOLE)
    for sql in SQL_STIRI_ARTICOLE_INDEXURI:
        conn.execute(sql)
    conn.execute(SQL_STIRI_EVIDENTIERI)
    conn.execute(SQL_STIRI_EVIDENTIERI_INDEX)


# v53: starea „citita” a unei stiri dintr-un rezultat (blueprints/stiri.py, `/api/stiri/rezultate/<id>/citite`). `rezultat` = id-ul mesajului din
# firul asistentului (`m_<hex>`), `cheie` = `<sectiune>/<12 hex din sha1 al titlului>`, facuta de Torqa si pastrata opac; `la` = momentul citirii
# (ISO UTC cu `Z`). Fara cheie straina spre `asistent_fir`: un backup restaurat poate purta rezultate pe care plafonul firului le-a taiat intre timp,
# iar o cheie straina ar anula tot restore-ul. In loc de ea, un trigger sterge randurile unui mesaj cand firul il taie (orice cale de stergere).
SQL_STIRI_CITITE = '''
    CREATE TABLE IF NOT EXISTS stiri_citite (
        rezultat TEXT NOT NULL,
        cheie TEXT NOT NULL,
        la TEXT NOT NULL,
        PRIMARY KEY (rezultat, cheie)
    ) WITHOUT ROWID
'''
SQL_STIRI_CITITE_TRIGGER = '''
    CREATE TRIGGER IF NOT EXISTS trg_stiri_citite_mesaj_sters AFTER DELETE ON asistent_fir
    BEGIN
        DELETE FROM stiri_citite WHERE rezultat = OLD.id;
    END
'''


def asigura_stiri_citite(conn):
    """Creeaza tabela `stiri_citite` si triggerul care o curata cand firul asistentului taie un mesaj, daca lipsesc. Nu pune niciun rand: o a doua
    rulare nu schimba nimic. Il folosesc migrarea v52->v53, `init_db` si self-heal-ul de la pornire (un db-upload de dinainte de v53 o lasa fara
    tabela; un `DROP TABLE asistent_fir` duce cu el si triggerul). Triggerul se pune doar cand `asistent_fir` exista (altfel ar da eroare); tranzactia
    o inchide apelantul."""
    conn.execute(SQL_STIRI_CITITE)
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'asistent_fir'").fetchone():
        conn.execute(SQL_STIRI_CITITE_TRIGGER)


# v54: marcajele generice (blueprints/marcaje.py, `/api/marcaje/<tip>`). `tip` = [a-z0-9-]{1,40} (`vault-pin`, mai tarziu `stire-later`), `cheie` = ce se
# marcheaza (o cale de vault, 1-300 de caractere), `la` = momentul marcajului (ISO UTC cu milisecunde si `Z`; ordinea listei: cele mai noi intai),
# `date` = JSON optional de cel mult 2 KB (`{"ordine": n}` pentru o ordine manuala, mai tarziu). Fara chei straine: cheia nu arata spre o tabela.
SQL_MARCAJE = '''
    CREATE TABLE IF NOT EXISTS marcaje (
        tip TEXT NOT NULL,
        cheie TEXT NOT NULL,
        la TEXT NOT NULL,
        date TEXT,
        PRIMARY KEY (tip, cheie)
    ) WITHOUT ROWID
'''


def asigura_marcaje(conn):
    """Creeaza tabela `marcaje` daca lipseste. Nu pune niciun rand: o a doua rulare nu schimba nimic. Il folosesc migrarea v53->v54, `init_db` si
    self-heal-ul de la pornire (un db-upload de dinainte de v54 o lasa fara tabela). Tranzactia o inchide apelantul."""
    conn.execute(SQL_MARCAJE)


def get_schema_version():
    """Get current schema version from schema_version table"""
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT version FROM schema_version LIMIT 1")
        row = cursor.fetchone()
        version = row['version'] if row else 1
    except Exception:
        version = 1
    conn.close()
    return version

def set_schema_version(version):
    """Set schema version in schema_version table"""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('DELETE FROM schema_version')
    cursor.execute('INSERT INTO schema_version (version) VALUES (?)', (version,))
    conn.commit()
    conn.close()

def migrate_v1_to_v2():
    """Migration from v1 to v2: Add clienti, echipamente, project_templates tables"""
    conn = get_db()
    cursor = conn.cursor()
    
    # Clienti table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS clienti (
            id TEXT PRIMARY KEY,
            nume TEXT NOT NULL,
            adresa TEXT,
            telefon TEXT,
            email TEXT,
            contact_principal TEXT,
            note TEXT,
            created_at TEXT
        )
    ''')
    
    # Echipamente table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS echipamente (
            id TEXT PRIMARY KEY,
            proiect_id TEXT NOT NULL,
            nume TEXT NOT NULL,
            producator TEXT,
            model TEXT,
            serial_number TEXT,
            params_json TEXT,
            created_at TEXT,
            updated_at TEXT,
            FOREIGN KEY (proiect_id) REFERENCES proiecte(id) ON DELETE CASCADE
        )
    ''')
    
    # Project templates table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS project_templates (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            tip TEXT DEFAULT 'PIF',
            default_checklist_json TEXT,
            default_tasks_json TEXT,
            created_at TEXT
        )
    ''')
    
    # Add tip_atasament column to atasamente if not exists
    try:
        cursor.execute("ALTER TABLE atasamente ADD COLUMN tip_atasament TEXT DEFAULT 'fisier'")
    except Exception:
        pass
    
    # Performance indexes
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_proiecte_status ON proiecte(status)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_proiecte_producator ON proiecte(producator)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_proiecte_tip ON proiecte(tip)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_tasks_proiect_id ON tasks(proiect_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_global_tasks_status ON global_tasks(status)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_tasks_proiect ON tasks(proiect_id)')
    # Tabele care nu mai exista pe o baza NOUA: jurnal/timer_sessions (scoase in v22),
    # atasamente (v28). Pe o baza veche ele inca sunt aici cand ruleaza v1->v2, deci
    # indexul are sens; pe una noua, `CREATE INDEX` pe o tabela inexistenta arunca si
    # OPRESTE tot lantul de migrari. Indexam doar ce exista.
    cursor.execute(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND name IN ('jurnal', 'timer_sessions', 'atasamente')")
    legacy = {row[0] for row in cursor.fetchall()}
    if 'jurnal' in legacy:
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_jurnal_proiect ON jurnal(proiect_id)')
    if 'timer_sessions' in legacy:
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_timer_proiect ON timer_sessions(proiect_id)')
    if 'atasamente' in legacy:
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_atasamente_proiect ON atasamente(proiect_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_echipamente_proiect ON echipamente(proiect_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_clienti_nume ON clienti(nume)')
    
    conn.commit()
    conn.close()
    logger.info("Migration v1->v2 completed: Added clienti, echipamente, project_templates tables")

def migrate_v2_to_v3():
    """Migration from v2 to v3: Add ordine to tasks, notify_on_complete/deadline to proiecte"""
    conn = get_db()
    cursor = conn.cursor()
    
    # Add ordine column to tasks table if not exists
    try:
        cursor.execute("ALTER TABLE tasks ADD COLUMN ordine INTEGER DEFAULT 0")
    except Exception:
        pass
    
    # Add notify_on_complete to proiecte if not exists
    try:
        cursor.execute("ALTER TABLE proiecte ADD COLUMN notify_on_complete INTEGER DEFAULT 1")
    except Exception:
        pass
    
    # Add notify_on_deadline to proiecte if not exists
    try:
        cursor.execute("ALTER TABLE proiecte ADD COLUMN notify_on_deadline INTEGER DEFAULT 1")
    except Exception:
        pass
    
    conn.commit()
    conn.close()
    logger.info("Migration v2->v3 completed: Added ordine to tasks, notify_on_complete/deadline to proiecte")

def migrate_v3_to_v4():
    """Migration from v3 to v4: Add budget_state, budget_audit tables for Budget Tracker"""
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS budget_state (
            user TEXT PRIMARY KEY,
            data TEXT NOT NULL,
            updated TEXT
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS budget_audit (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,
            user TEXT NOT NULL,
            action TEXT NOT NULL,
            field TEXT,
            old_value TEXT,
            new_value TEXT
        )
    ''')

    cursor.execute('CREATE INDEX IF NOT EXISTS idx_budget_audit_user_ts ON budget_audit(user, ts DESC)')

    conn.commit()
    conn.close()
    logger.info("Migration v3->v4 completed: Added budget_state, budget_audit tables")

def migrate_v4_to_v5():
    """v4 -> v5: per-project dynamic checklist categories.

    Adds a new table `checklist_categorii(id, proiect_id, nume, ordine, created_at)`
    and a nullable `categorie_id` column on the existing `checklist_pif` table.
    Legacy items keep categorie_id = NULL and surface in a virtual "Fara categorie"
    bucket on the client. Migration is idempotent — running it twice is a no-op.
    """
    conn = get_db()
    cursor = conn.cursor()

    # checklist_pif a fost sters (v23) — pe un DB nou tabela nu mai exista,
    # deci nu e nimic de migrat. v23 oricum face DROP dupa lantul de migratii.
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='checklist_pif'")
    if cursor.fetchone() is None:
        conn.close()
        return

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS checklist_categorii (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            proiect_id TEXT NOT NULL,
            nume TEXT NOT NULL,
            ordine INTEGER DEFAULT 0,
            created_at TEXT
        )
    ''')

    # Add nullable FK column on checklist_pif if it does not exist already.
    cursor.execute("PRAGMA table_info(checklist_pif)")
    cols = {row[1] for row in cursor.fetchall()}
    if 'categorie_id' not in cols:
        cursor.execute("ALTER TABLE checklist_pif ADD COLUMN categorie_id INTEGER")

    cursor.execute('CREATE INDEX IF NOT EXISTS idx_checklist_categorii_proiect ON checklist_categorii(proiect_id, ordine)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_checklist_pif_categorie ON checklist_pif(categorie_id)')

    conn.commit()
    conn.close()
    logger.info("Migration v4->v5 completed: Added checklist_categorii + categorie_id column")


def migrate_v5_to_v6():
    """Remove unused `interconexiuni` column from parametri_master.
    Requires SQLite 3.35+ (March 2021) for ALTER TABLE DROP COLUMN.
    """
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='parametri_master'")
    if not cursor.fetchone():
        logger.info("Migration v5->v6: parametri_master does not exist yet, skipping")
        conn.close()
        return
    cursor.execute("PRAGMA table_info(parametri_master)")
    cols = {row[1] for row in cursor.fetchall()}
    if 'interconexiuni' in cols:
        cursor.execute('ALTER TABLE parametri_master DROP COLUMN interconexiuni')
        conn.commit()
        logger.info("Migration v5->v6: dropped parametri_master.interconexiuni")
    else:
        logger.info("Migration v5->v6: interconexiuni already absent")
    conn.close()


def migrate_v6_to_v7():
    """Add `pdf_extra` JSON column to parametri_master for value enums,
    notes, dependencies, examples, formulae extracted from PDF manuals.
    Istoric: parametri_master a fost sters in v28, migrarea e no-op pe DB nou."""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='parametri_master'")
    if not cursor.fetchone():
        logger.info("Migration v6->v7: parametri_master does not exist yet, skipping")
        conn.close()
        return
    cursor.execute("PRAGMA table_info(parametri_master)")
    cols = {row[1] for row in cursor.fetchall()}
    if 'pdf_extra' not in cols:
        cursor.execute('ALTER TABLE parametri_master ADD COLUMN pdf_extra TEXT')
        conn.commit()
        logger.info("Migration v6->v7: added parametri_master.pdf_extra")
    else:
        logger.info("Migration v6->v7: pdf_extra already present")
    conn.close()


def migrate_v7_to_v8():
    """v7 -> v8: elaborate project tasks.
      - tasks: + descriere, + recurenta, + updated_at
      - timer_sessions: + task_id (per-task time tracking)
      - new table task_subtasks (lightweight checklist items under a task)
    Idempotent — column existence checked, CREATE IF NOT EXISTS."""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()

    cursor.execute("PRAGMA table_info(tasks)")
    tcols = {row[1] for row in cursor.fetchall()}
    if 'descriere' not in tcols:
        cursor.execute('ALTER TABLE tasks ADD COLUMN descriere TEXT')
    if 'recurenta' not in tcols:
        cursor.execute('ALTER TABLE tasks ADD COLUMN recurenta TEXT')
    if 'updated_at' not in tcols:
        cursor.execute('ALTER TABLE tasks ADD COLUMN updated_at TEXT')

    # timer_sessions e istoric (drop in v22) — altereaza doar daca mai exista
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='timer_sessions'")
    if cursor.fetchone():
        cursor.execute("PRAGMA table_info(timer_sessions)")
        scols = {row[1] for row in cursor.fetchall()}
        if 'task_id' not in scols:
            cursor.execute('ALTER TABLE timer_sessions ADD COLUMN task_id TEXT')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS task_subtasks (
            id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL,
            titlu TEXT NOT NULL,
            done INTEGER DEFAULT 0,
            ordine INTEGER DEFAULT 0,
            created_at TEXT
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_task_subtasks_task ON task_subtasks(task_id, ordine)')

    conn.commit()
    conn.close()
    logger.info("Migration v7->v8: elaborate tasks (descriere, recurenta, subtasks, per-task timer)")


def migrate_v8_to_v9():
    """v8 -> v9: recurrence on daily (global) tasks. Idempotent."""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(global_tasks)")
    cols = {row[1] for row in cursor.fetchall()}
    if 'recurenta' not in cols:
        cursor.execute('ALTER TABLE global_tasks ADD COLUMN recurenta TEXT')
        conn.commit()
        logger.info("Migration v8->v9: added global_tasks.recurenta")
    else:
        logger.info("Migration v8->v9: global_tasks.recurenta already present")
    conn.close()


def migrate_v9_to_v10():
    """v9 -> v10: drive fault / alarm / warning codes extracted from the
    manufacturer manuals. Sibling dataset to parametri_master. Idempotent."""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS fault_codes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            producator TEXT NOT NULL,
            familie TEXT NOT NULL,
            cod TEXT NOT NULL,
            cod_secundar TEXT,
            tip TEXT,
            nume TEXT,
            cauza TEXT,
            remediu TEXT,
            reactie TEXT,
            confirmare TEXT,
            extra_json TEXT,
            pagina INTEGER,
            sursa TEXT
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_fault_codes_fam ON fault_codes(producator, familie)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_fault_codes_cod ON fault_codes(cod)')
    conn.commit()
    conn.close()
    logger.info("Migration v9->v10: added fault_codes table")


def migrate_v10_to_v11():
    """v10 -> v11: time tracking for daily (global) tasks. A separate table so
    timer_sessions (proiect_id NOT NULL, FK to proiecte) stays untouched.
    Manual time entries land here too, with stop_time set up-front. Idempotent."""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS global_task_sessions (
            id TEXT PRIMARY KEY,
            global_task_id TEXT NOT NULL,
            start_time TEXT NOT NULL,
            stop_time TEXT,
            durata_secunde INTEGER,
            FOREIGN KEY (global_task_id) REFERENCES global_tasks(id) ON DELETE CASCADE
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_gts_task ON global_task_sessions(global_task_id)')
    conn.commit()
    conn.close()
    logger.info("Migration v10->v11: added global_task_sessions table")


def migrate_v11_to_v12():
    """v11 -> v12: housekeeping.
      - Drop redundant indexes (idx_parametri_master_familie, idx_parametri_master_parametru,
        idx_tasks_proiect, idx_budget_audit_user) — equivalents already exist
        (idx_param_familie, idx_param_cod, idx_tasks_proiect_id, idx_budget_audit_user_ts).
      - Drop orphan tables (audit_log, parametri_std) — superseded by budget_audit
        and parametri_master respectively.
      - Add prune_budget_audit trigger to cap budget_audit at 5000 most-recent
        entries per user (prevents unbounded growth).

    NOTE: task_subtasks.task_id has no FK constraint. Adding one requires
    table recreation in SQLite. Application code must DELETE orphan rows
    when deleting tasks (see delete_global_task fix in app.py).
    Idempotent."""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()

    cursor.execute('DROP INDEX IF EXISTS idx_parametri_master_familie')
    cursor.execute('DROP INDEX IF EXISTS idx_parametri_master_parametru')
    cursor.execute('DROP INDEX IF EXISTS idx_tasks_proiect')
    cursor.execute('DROP INDEX IF EXISTS idx_budget_audit_user')
    cursor.execute('DROP TABLE IF EXISTS audit_log')
    cursor.execute('DROP TABLE IF EXISTS parametri_std')

    # Ensure task_subtasks has an index on task_id (orphans must be cleaned by app code).
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_task_subtasks_task_id ON task_subtasks(task_id)')

    # Cap budget_audit at 5000 most-recent rows per user.
    cursor.execute('''
        CREATE TRIGGER IF NOT EXISTS prune_budget_audit
        AFTER INSERT ON budget_audit
        BEGIN
          DELETE FROM budget_audit WHERE id IN (
            SELECT id FROM budget_audit
            WHERE user = NEW.user
            ORDER BY id ASC
            LIMIT MAX(0, (SELECT COUNT(*) FROM budget_audit WHERE user = NEW.user) - 5000)
          );
        END;
    ''')

    conn.commit()
    conn.close()
    logger.info("Migration v11->v12: dropped redundant indexes/orphan tables, added prune_budget_audit trigger")


def migrate_v12_to_v13():
    """v12 -> v13: clean ABB parameter descriptions.
    349 params had "(Only visible when ...)" or "(Visible when ...)" prefixes
    baked into `descriere` from ABB manual parsing. Extract these into a new
    `conditie_vizibilitate` column and strip them from the description.
    Idempotent."""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()

    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='parametri_master'")
    if not cursor.fetchone():
        conn.close()
        logger.info("Migration v12->v13: parametri_master does not exist yet, skipping")
        return

    # Add column if missing
    cursor.execute("PRAGMA table_info(parametri_master)")
    cols = {row[1] for row in cursor.fetchall()}
    if 'conditie_vizibilitate' not in cols:
        cursor.execute('ALTER TABLE parametri_master ADD COLUMN conditie_vizibilitate TEXT')

    # Extract "(Only visible ...)" / "(Visible when ...)" from descriere
    # Also strip residual punctuation (e.g. ". Temperature..." -> "Temperature...")
    import re
    pattern = re.compile(r'^\s*\((?:Only )?[Vv]isible\b[^)]*\)[\s.,;:]*')
    cursor.execute("SELECT id, descriere FROM parametri_master WHERE descriere LIKE '%(Only visible%' OR descriere LIKE '%(Visible when%'")
    rows = cursor.fetchall()
    updated = 0
    for row_id, desc in rows:
        m = pattern.match(desc or '')
        if m:
            condition = m.group(0).strip().strip('()')
            clean_desc = desc[m.end():].strip()
            # Capitalize first letter of cleaned description
            if clean_desc and clean_desc[0].islower():
                clean_desc = clean_desc[0].upper() + clean_desc[1:]
            cursor.execute('UPDATE parametri_master SET descriere = ?, conditie_vizibilitate = ? WHERE id = ?',
                           (clean_desc, condition, row_id))
            updated += 1

    conn.commit()
    conn.close()
    logger.info(f"Migration v12->v13: added conditie_vizibilitate, cleaned {updated} param descriptions")


def migrate_v13_to_v14():
    """v13 -> v14: add FOREIGN KEY + ON DELETE CASCADE to task_subtasks.task_id.
    SQLite requires table recreation. Idempotent — skips if FK already exists."""
    conn = sqlite3.connect(DATABASE_PATH)
    conn.execute("PRAGMA foreign_keys = OFF")
    cursor = conn.cursor()

    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='task_subtasks'")
    if not cursor.fetchone():
        conn.close()
        return

    cursor.execute("PRAGMA foreign_key_list(task_subtasks)")
    if cursor.fetchone():
        conn.close()
        return

    cursor.execute("BEGIN")
    cursor.execute('''
        CREATE TABLE task_subtasks_new (
            id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL,
            titlu TEXT NOT NULL,
            done INTEGER DEFAULT 0,
            ordine INTEGER DEFAULT 0,
            created_at TEXT,
            FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
        )
    ''')
    cursor.execute("INSERT INTO task_subtasks_new SELECT id, task_id, titlu, done, ordine, created_at FROM task_subtasks")
    cursor.execute("DROP TABLE task_subtasks")
    cursor.execute("ALTER TABLE task_subtasks_new RENAME TO task_subtasks")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_task_subtasks_task_id ON task_subtasks(task_id)")
    cursor.execute("COMMIT")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.close()
    logger.info("Migration v13->v14: added FK constraint on task_subtasks.task_id")


def migrate_v14_to_v15():
    """v14 -> v15: add enum_labels column to parametri_master.

    Stores JSON blob with value→label mapping extracted from drive backups.
    Example: {"0": "Off", "1": "On", "2": "Above limit"}
    Idempotent — skips if column already exists.
    """
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='parametri_master'")
    if not cursor.fetchone():
        logger.info("Migration v14->v15: parametri_master does not exist yet, skipping")
        conn.close()
        return
    cursor.execute("PRAGMA table_info(parametri_master)")
    cols = [row[1] for row in cursor.fetchall()]
    if 'enum_labels' not in cols:
        cursor.execute('ALTER TABLE parametri_master ADD COLUMN enum_labels TEXT')
        conn.commit()
        logger.info("Migration v14->v15: added enum_labels column to parametri_master")
    conn.close()


def migrate_v15_to_v16():
    """v15 -> v16: add descrieri_json column to echipamente.

    Stores {parametru_code: description} extracted from drive backups/parser.
    Used to display parameter descriptions even when parametri_master doesn't
    have them — the backup XML often includes names that the DB lacks.
    Idempotent — skips if column already exists.
    """
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(echipamente)")
    cols = [row[1] for row in cursor.fetchall()]
    if 'descrieri_json' not in cols:
        cursor.execute('ALTER TABLE echipamente ADD COLUMN descrieri_json TEXT')
        conn.commit()
        logger.info("Migration v15->v16: added descrieri_json column to echipamente")
    conn.close()


def migrate_v16_to_v17():
    """v16 -> v17: add performance indexes on timer_sessions for task_id and
    subtask_id columns. These are hit by the project-task list query and
    subtask timer lookups. Idempotent (CREATE INDEX IF NOT EXISTS)."""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    # timer_sessions e istoric (drop in v22) — indexeaza doar daca mai exista
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='timer_sessions'")
    if cursor.fetchone():
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_timer_sessions_task_id ON timer_sessions(task_id)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_timer_sessions_subtask_id ON timer_sessions(subtask_id)')
    conn.commit()
    conn.close()
    logger.info("Migration v16->v17: added timer_sessions indexes on task_id, subtask_id")


def migrate_v17_to_v18():
    """v17 -> v18: per-task attachments. Rebuild atasamente with nullable
    proiect_id plus task_id / global_task_id columns (FK CASCADE). Table
    rebuild is required because SQLite cannot drop NOT NULL on proiect_id."""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    # atasamente a plecat in v28: pe o baza noua tabela nu exista deloc, iar
    # `PRAGMA table_info` pe ceva inexistent intoarce zero randuri — adica exact
    # semnatura lui „lipseste task_id". Fara verificarea asta am reconstrui o
    # tabela care nu e acolo si am opri lantul de migrari.
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='atasamente'")
    if not cursor.fetchone():
        conn.close()
        return
    cursor.execute("PRAGMA table_info(atasamente)")
    cols = [row[1] for row in cursor.fetchall()]
    if 'task_id' not in cols:
        cursor.execute('PRAGMA foreign_keys=OFF')
        cursor.execute('''
            CREATE TABLE atasamente_new (
                id TEXT PRIMARY KEY,
                proiect_id TEXT,
                task_id TEXT,
                global_task_id TEXT,
                nume_fisier TEXT NOT NULL,
                tip_fisier TEXT,
                dimensiune INTEGER,
                data TEXT,
                cale_locala TEXT NOT NULL,
                tip_atasament TEXT DEFAULT 'fisier',
                FOREIGN KEY (proiect_id) REFERENCES proiecte(id) ON DELETE CASCADE,
                FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE,
                FOREIGN KEY (global_task_id) REFERENCES global_tasks(id) ON DELETE CASCADE
            )
        ''')
        cursor.execute('''
            INSERT INTO atasamente_new (id, proiect_id, nume_fisier, tip_fisier, dimensiune, data, cale_locala, tip_atasament)
            SELECT id, proiect_id, nume_fisier, tip_fisier, dimensiune, data, cale_locala, tip_atasament FROM atasamente
        ''')
        cursor.execute('DROP TABLE atasamente')
        cursor.execute('ALTER TABLE atasamente_new RENAME TO atasamente')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_atasamente_proiect ON atasamente(proiect_id)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_atasamente_task ON atasamente(task_id)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_atasamente_global_task ON atasamente(global_task_id)')
        conn.commit()
        logger.info("Migration v17->v18: atasamente rebuilt with task_id/global_task_id, proiect_id nullable")
    conn.close()


def migrate_v18_to_v19():
    """v18 -> v19: drop the FK on task_subtasks.task_id. task_subtasks is shared
    by BOTH project tasks (tasks.id) and global tasks (global_tasks.id), so the FK
    to tasks(id) added in v14 wrongly rejects global-task subtasks (500 on insert).
    Orphan cleanup on task delete is handled in app code (delete_task /
    delete_global_task). Idempotent — skips if the table already has no FK."""
    conn = sqlite3.connect(DATABASE_PATH)
    conn.execute("PRAGMA foreign_keys = OFF")
    cursor = conn.cursor()

    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='task_subtasks'")
    if not cursor.fetchone():
        conn.close()
        return

    cursor.execute("PRAGMA foreign_key_list(task_subtasks)")
    if not cursor.fetchone():
        conn.close()
        return  # no FK — nothing to do

    cursor.execute("BEGIN")
    cursor.execute('''
        CREATE TABLE task_subtasks_new (
            id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL,
            titlu TEXT NOT NULL,
            done INTEGER DEFAULT 0,
            ordine INTEGER DEFAULT 0,
            created_at TEXT
        )
    ''')
    cursor.execute("INSERT INTO task_subtasks_new SELECT id, task_id, titlu, done, ordine, created_at FROM task_subtasks")
    cursor.execute("DROP TABLE task_subtasks")
    cursor.execute("ALTER TABLE task_subtasks_new RENAME TO task_subtasks")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_task_subtasks_task ON task_subtasks(task_id, ordine)")
    cursor.execute("COMMIT")
    conn.close()
    logger.info("Migration v18->v19: removed FK on task_subtasks.task_id (shared project+global tasks)")


def migrate_v19_to_v20():
    """v19 -> v20: permanently remove the Budget Tracker feature. Drops the
    prune_budget_audit trigger, the idx_budget_audit_user_ts index, and the
    budget_audit / budget_state tables (created in v4/v12). Idempotent —
    DROP ... IF EXISTS, so it's a no-op once the objects are gone."""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cursor.execute("DROP TRIGGER IF EXISTS prune_budget_audit")
    cursor.execute("DROP INDEX IF EXISTS idx_budget_audit_user_ts")
    cursor.execute("DROP INDEX IF EXISTS idx_budget_audit_user")
    cursor.execute("DROP TABLE IF EXISTS budget_audit")
    cursor.execute("DROP TABLE IF EXISTS budget_state")
    conn.commit()
    conn.close()
    logger.info("Migration v19->v20: dropped Budget Tracker tables (budget_state, budget_audit)")


def migrate_v20_to_v21():
    """v20 -> v21: daily planner ("Astazi" board on Home). Adds a planned-date
    column (data_planificata) INDEPENDENT of the deadline (data_scadenta), plus a
    board-only ordering column (ordine_agenda), on both project tasks (tasks) and
    daily/global tasks (global_tasks). Planning never touches data_scadenta.
    Idempotent — each ALTER is guarded by PRAGMA table_info."""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(tasks)")
    tcols = {row[1] for row in cursor.fetchall()}
    if 'data_planificata' not in tcols:
        cursor.execute('ALTER TABLE tasks ADD COLUMN data_planificata TEXT')
    if 'ordine_agenda' not in tcols:
        cursor.execute('ALTER TABLE tasks ADD COLUMN ordine_agenda INTEGER DEFAULT 0')
    cursor.execute("PRAGMA table_info(global_tasks)")
    gcols = {row[1] for row in cursor.fetchall()}
    if 'data_planificata' not in gcols:
        cursor.execute('ALTER TABLE global_tasks ADD COLUMN data_planificata TEXT')
    if 'ordine_agenda' not in gcols:
        cursor.execute('ALTER TABLE global_tasks ADD COLUMN ordine_agenda INTEGER DEFAULT 0')
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_tasks_planificata ON tasks(data_planificata) WHERE data_planificata IS NOT NULL AND data_planificata != ''")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_global_tasks_planificata ON global_tasks(data_planificata) WHERE data_planificata IS NOT NULL AND data_planificata != ''")
    conn.commit()
    conn.close()
    logger.info("Migration v20->v21: added data_planificata + ordine_agenda to tasks & global_tasks")


def migrate_v21_to_v22():
    """v21 -> v22: permanently remove the timer & jurnal features. Orele se
    ponteaza in e100 (softul intern de pontaj), iar intrarile de jurnal se scriu
    in observatiile proiectului. Drops jurnal, timer_sessions,
    global_task_sessions and their indexes. Idempotent — DROP ... IF EXISTS."""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    for idx in ('idx_jurnal_proiect', 'idx_timer_proiect', 'idx_timer_task',
                'idx_timer_subtask', 'idx_timer_sessions_task_id',
                'idx_timer_sessions_subtask_id', 'idx_gts_task'):
        cursor.execute(f'DROP INDEX IF EXISTS {idx}')
    cursor.execute('DROP TABLE IF EXISTS jurnal')
    cursor.execute('DROP TABLE IF EXISTS timer_sessions')
    cursor.execute('DROP TABLE IF EXISTS global_task_sessions')
    conn.commit()
    conn.close()
    logger.info("Migration v21->v22: dropped timer & jurnal tables (jurnal, timer_sessions, global_task_sessions)")


def migrate_v22_to_v23():
    """v22 -> v23: sterge complet features moarte (fara UI): Checklist PIF,
    Template-uri proiect si Hermes (asistentul AI). Drops checklist_pif,
    checklist_categorii, project_templates, assistant_memory + indexurile lor.
    Idempotent — DROP ... IF EXISTS."""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    for idx in ('idx_checklist_proiect', 'idx_checklist_categorii_proiect',
                'idx_checklist_pif_categorie'):
        cursor.execute(f'DROP INDEX IF EXISTS {idx}')
    cursor.execute('DROP TABLE IF EXISTS checklist_pif')
    cursor.execute('DROP TABLE IF EXISTS checklist_categorii')
    cursor.execute('DROP TABLE IF EXISTS project_templates')
    cursor.execute('DROP TABLE IF EXISTS assistant_memory')
    conn.commit()
    conn.close()
    logger.info("Migration v22->v23: dropped checklist_pif, checklist_categorii, project_templates, assistant_memory")


def migrate_v23_to_v24():
    """v23 -> v24: Gantt de proiect. Adauga pe taskurile de proiect coloane de
    planificare explicita (data_start, progres 0-100, is_milestone) si un tabel de
    dependente task_dependencies (predecesor -> succesor, tip FS/SS/FF/SF, lag in
    zile). Dependentele sunt STRICT intre taskuri de proiect. Idempotent."""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(tasks)")
    tcols = {row[1] for row in cursor.fetchall()}
    if 'data_start' not in tcols:
        cursor.execute('ALTER TABLE tasks ADD COLUMN data_start TEXT')
    if 'progres' not in tcols:
        cursor.execute('ALTER TABLE tasks ADD COLUMN progres INTEGER DEFAULT 0')
    if 'is_milestone' not in tcols:
        cursor.execute('ALTER TABLE tasks ADD COLUMN is_milestone INTEGER DEFAULT 0')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS task_dependencies (
            id TEXT PRIMARY KEY,
            proiect_id TEXT NOT NULL,
            predecessor_id TEXT NOT NULL,
            successor_id TEXT NOT NULL,
            tip TEXT DEFAULT 'FS',
            lag INTEGER DEFAULT 0,
            created_at TEXT,
            FOREIGN KEY (proiect_id) REFERENCES proiecte(id) ON DELETE CASCADE,
            FOREIGN KEY (predecessor_id) REFERENCES tasks(id) ON DELETE CASCADE,
            FOREIGN KEY (successor_id) REFERENCES tasks(id) ON DELETE CASCADE
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_deps_proiect ON task_dependencies(proiect_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_deps_succ ON task_dependencies(successor_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_deps_pred ON task_dependencies(predecessor_id)')
    conn.commit()
    conn.close()
    logger.info("Migration v23->v24: tasks.data_start/progres/is_milestone + task_dependencies")


def migrate_v24_to_v25():
    """v24 -> v25: Gantt phases (Plane-style cycles). Adds an optional phase label
    on project tasks so the Gantt can group them under collapsible summary bars.
    Idempotent."""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(tasks)")
    tcols = {row[1] for row in cursor.fetchall()}
    if 'faza' not in tcols:
        cursor.execute('ALTER TABLE tasks ADD COLUMN faza TEXT')
    conn.commit()
    conn.close()
    logger.info("Migration v24->v25: added tasks.faza")


def migrate_v25_to_v26():
    """v25 -> v26: implementation periods per project (separate from tasks). Each
    has a start/end + a location (site = santier / sediu = birou EGB). Idempotent."""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS implementari (
            id TEXT PRIMARY KEY,
            proiect_id TEXT NOT NULL,
            data_start TEXT,
            data_sfarsit TEXT,
            locatie TEXT DEFAULT 'site',
            faza TEXT DEFAULT 'implementare',
            eticheta TEXT,
            ordine INTEGER DEFAULT 0,
            created_at TEXT,
            FOREIGN KEY (proiect_id) REFERENCES proiecte(id) ON DELETE CASCADE
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_implementari_proiect ON implementari(proiect_id)')
    conn.commit()
    conn.close()
    logger.info("Migration v25->v26: added implementari table")


def migrate_v26_to_v27():
    """v26 -> v27: link a project to its Obsidian vault folder (wiki notes).
    vault_folder holds a vault-relative folder path, e.g.
    'wiki/job/projects/imsat-biochem-podari'. The column was added manually on
    the production DB before this migration existed, so it may already be
    present. Idempotent."""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(proiecte)")
    pcols = {row[1] for row in cursor.fetchall()}
    if 'vault_folder' not in pcols:
        cursor.execute('ALTER TABLE proiecte ADD COLUMN vault_folder TEXT')
    conn.commit()
    conn.close()
    logger.info("Migration v26->v27: added proiecte.vault_folder")


def migrate_v27_to_v28():
    """v27 -> v28: restrangere de scop — scoate biblioteca tehnica din aplicatie.

    Sterge:
      - parametri_master  (~14.800 randuri) si fault_codes (~3.850) — catalog de
        referinta fara nicio legatura cu proiectele. Parametrii si codurile de
        eroare se iau din manualul producatorului, unde ai sursa citabila.
      - echipamente — reintroducere manuala a ceva ce skill-ul drive-backup
        extrage determinist din .dcparamsbak / STARTER, in wiki.
      - atasamente — backup-urile brute stau in vault (raw/projects/<slug>/),
        nu in DB-ul aplicatiei.

    Datele au fost arhivate inainte in vault:
    raw/pif-dashboard/2026-07-27-inainte-de-v28/ (JSON + CSV per tabela +
    snapshot integral). Fisierele urcate raman pe disc in UPLOAD_FOLDER —
    migratia nu sterge nimic din filesystem.

    Idempotenta. clienti ramane (alimenteaza autocomplete-ul de Client).
    """
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    for idx in ('idx_atasamente_proiect', 'idx_atasamente_task',
                'idx_atasamente_global_task', 'idx_echipamente_proiect',
                'idx_fault_codes_fam', 'idx_fault_codes_cod'):
        cursor.execute(f'DROP INDEX IF EXISTS {idx}')
    for table in ('parametri_master', 'fault_codes', 'echipamente', 'atasamente'):
        cursor.execute(f'DROP TABLE IF EXISTS {table}')
    conn.commit()
    conn.close()
    logger.info("Migration v27->v28: dropped parametri_master, fault_codes, "
                "echipamente, atasamente")


# Coloanele care tin o data calendaristica. `notify_on_deadline` NU e aici: e un
# boolean al carui nume contine „deadline". `created_at`/`data_crearii` sunt
# timestampuri scrise de cod, nu de utilizator.
# `proiecte` nu mai are nicio coloana de data scrisa de utilizator: `data_incepere`
# a plecat in v36, iar `data_finalizare` o pune serverul. Fara scoaterea de aici,
# self-heal-ul o re-adauga la prima pornire si anuleaza migrarea.
COLOANE_DATA = (
    ('tasks', ('data_scadenta', 'data_planificata', 'data_start', 'data_finalizare')),
    ('global_tasks', ('data_scadenta', 'data_planificata', 'data_finalizare')),
    ('implementari', ('data_start', 'data_sfarsit')),
)


def migrate_v28_to_v29():
    """v28 -> v29: normalizeaza datele care nu sunt ISO.

    API-ul stoca pana acum orice string primit, fara validare, asa ca in baza au
    ajuns `23.02.2026` (deadline de proiect) si `02.07.2026` (scadenta de task).
    Nu erau gresite pentru un om, dar erau invizibile pentru aplicatie: Calendarul
    si Planificatorul nu le puteau aseza pe nicio zi si le sareau in tacere.

    De acum intrarea e pazita de utils.norm_date(), chemata din get_json_or_400().
    Migratia asta curata ce s-a scris inainte de paza.

    Idempotenta: atinge doar valorile care NU incep cu AAAA-LL-ZZ. Ce nu poate
    converti ramane neatins si e raportat in log — mai bine o valoare ciudata pe
    care o vezi decat una pe care am ghicit-o gresit.
    """
    from utils import norm_date   # import tarziu: utils importa database

    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    schimbate, nereusite = 0, []

    tabele = {r['name'] for r in cursor.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}

    for tabel, coloane in COLOANE_DATA:
        if tabel not in tabele:
            continue
        existente = {r[1] for r in cursor.execute(f'PRAGMA table_info({tabel})')}
        for col in coloane:
            if col not in existente:
                continue
            randuri = cursor.execute(
                f'SELECT id, "{col}" AS v FROM "{tabel}" '
                f'WHERE "{col}" IS NOT NULL AND "{col}" != "" '
                f'AND "{col}" NOT GLOB "[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*"'
            ).fetchall()
            for r in randuri:
                try:
                    nou = norm_date(r['v'], col)
                except ValueError:
                    nereusite.append(f'{tabel}.{col}={r["v"]!r} (id {r["id"]})')
                    continue
                cursor.execute(f'UPDATE "{tabel}" SET "{col}" = ? WHERE id = ?',
                               (nou, r['id']))
                schimbate += 1
                logger.info(f'Migration v28->v29: {tabel}.{col} {r["v"]!r} -> {nou!r}')

    conn.commit()
    conn.close()
    logger.info(f'Migration v28->v29: normalized {schimbate} date value(s)')
    if nereusite:
        logger.warning('Migration v28->v29: could not parse, left untouched: '
                       + '; '.join(nereusite))


def migrate_v29_to_v30():
    """v29 -> v30: perioadele au FAZA. Deadline-ul de proiect pleaca.

    Ion, 2026-07-27: „eu practic niciodata nu ma iau dupa deadline. Noi nu intram
    in deadline-uri din partea clientului niciodata. Practic exista perioada de
    pregatire proiect si perioada de implementare in site, care pot sa le stiu."

    Datele confirmau deja: 2 proiecte din 18 aveau deadline, iar unul era scris
    `23.02.2026` — invizibil in Calendar luni intregi, reparat abia de v29.
    `notify_on_deadline` era 1 pe TOATE cele 18: un comutator care nu comuta nimic.

    `faza` e INDEPENDENTA de `locatie`. PIF-ul poate fi si la sediu, si in site,
    uneori in doua etape — deci „unde esti" si „in ce faza esti" sunt doua fapte
    separate, nu unul cu doua nume.

    Backfill-ul deduce faza din locatie (sediu -> pregatire, site -> implementare).
    E o ghicire, dar una corecta pentru toate cele 12 randuri existente: singura
    intrare `sediu` din tot anul e „Parametrizare atelier", adica exact pregatire.
    Orice rand gresit se corecteaza din interfata.

    Arhiva datelor sterse: raw/pif-dashboard/2026-07-27-inainte-de-v30/ in vault.
    Idempotenta.
    """
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()

    impl_cols = {r[1] for r in cursor.execute('PRAGMA table_info(implementari)')}
    if 'faza' not in impl_cols:
        cursor.execute("ALTER TABLE implementari ADD COLUMN faza TEXT DEFAULT 'implementare'")
        cursor.execute("UPDATE implementari SET faza = CASE WHEN locatie = 'sediu' "
                       "THEN 'pregatire' ELSE 'implementare' END")
        logger.info('Migration v29->v30: added implementari.faza, backfilled from locatie')

    proj_cols = {r[1] for r in cursor.execute('PRAGMA table_info(proiecte)')}
    for col in ('deadline', 'notify_on_deadline'):
        if col in proj_cols:
            cursor.execute(f'ALTER TABLE proiecte DROP COLUMN {col}')
            logger.info(f'Migration v29->v30: dropped proiecte.{col}')

    conn.commit()
    conn.close()
    logger.info('Migration v29->v30 completed')


def migrate_v30_to_v31():
    """v30 -> v31: proiectele au DOUA statusuri, atat.

    Ion: „practic imi trebuiesc doua statusuri la proiecte: in pregatire si
    finalizat."

    Datele sustineau deja restrangerea: din 18 proiecte, 8 erau `finalizat`,
    7 `pregatire` si 3 `in_lucru`. `in_asteptare`, `blocat` si `anulat` erau
    definite in cod dar NEFOLOSITE de niciun rand — optiuni pe care nu le-a ales
    nimeni niciodata.

    Orice nu e `finalizat` devine `pregatire`. Nu se pierde informatie: distinctia
    dintre „in lucru" si „in pregatire" n-a fost niciodata folosita la o decizie,
    iar cand esti efectiv pe teren o spun PERIOADELE, nu statusul.

    Idempotenta.
    """
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cursor.execute("SELECT status, COUNT(*) FROM proiecte WHERE status != 'finalizat' "
                   "AND status != 'pregatire' GROUP BY status")
    de_mutat = cursor.fetchall()
    cursor.execute("UPDATE proiecte SET status = 'pregatire' "
                   "WHERE status IS NULL OR status NOT IN ('pregatire', 'finalizat')")
    n = cursor.rowcount
    conn.commit()
    conn.close()
    if n:
        logger.info('Migration v30->v31: %d proiect(e) mutate la „pregatire" (%s)'
                    % (n, ', '.join('%s=%d' % (s or 'NULL', c) for s, c in de_mutat)))
    logger.info('Migration v30->v31 completed')


def migrate_v31_to_v32():
    """v31 -> v32: scoate `tasks.faza`.

    Nu era o coloana goala, era o FUNCTIE PE JUMATATE: gruparea taskurilor pe faze
    (WBS) in Gantt-ul de proiect si in exportul PDF, cu antet si bara de rezumat
    per grup. Codul era viu si corect — dar NICIUN formular din aplicatie nu putea
    seta campul, deci ramura nu s-a executat niciodata si n-avea cum. Toate cele 37
    de randuri erau goale sau NULL.

    Confuzia in plus: din v30 exista `implementari.faza`, care se foloseste. Doua
    coloane cu acelasi nume, una vie si una imposibil de completat, e o capcana.

    ATENTIE: self-heal-ul care re-rula v24->v25 cand lipsea `tasks.faza` a fost
    scos in acelasi commit. Fara asta, coloana ar fi fost adaugata la loc la prima
    pornire de dupa migrare.

    Idempotenta.
    """
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cols = {r[1] for r in cursor.execute('PRAGMA table_info(tasks)')}
    if 'faza' in cols:
        cursor.execute('ALTER TABLE tasks DROP COLUMN faza')
        logger.info('Migration v31->v32: dropped tasks.faza')
    conn.commit()
    conn.close()
    logger.info('Migration v31->v32 completed')


def migrate_v32_to_v33():
    """v32 -> v33: taskul are O SINGURA data. `data_planificata` pleaca.

    Ion, 2026-07-27: „mi-am luat un task fara deadline in ziua de astazi (…) dupa
    am vazut ca nu se poate si (…) deja stiu cand l-as putea face. Deci mutarea
    este practic un deadline. Si trebuie sa fie adaugat ca deadline pur, sa nu mai
    dublam atat notiunile."

    Datele confirmau ca distinctia era fictiva. Din 37 de taskuri de proiect:
    6 aveau ambele date si EGALE, 3 le aveau diferite — toate cu exact o zi,
    semnatura butonului „mâine" de pe vechea regula — iar 16 aveau doar una din
    doua. La cele globale, un singur rand din 15 diferea.

    Ce ramane: `data_scadenta`, termenul. Boardul „Astazi" devine „scadent azi sau
    restant", iar a pune un task pe azi inseamna a-i da termenul de azi.

    Backfill: unde exista doar `data_planificata`, ea DEVINE termenul (altfel
    taskul si-ar pierde data si ar disparea de pe board). Unde exista amandoua si
    difera, pastram `data_scadenta` — a lua data de plan ar amana in tacere un
    termen deja depasit.

    ATENTIE: self-heal-ul care re-rula v20->v21 cand lipsea `data_planificata` a
    fost restrans la `ordine_agenda` in acelasi commit. Fara asta, coloana ar fi
    fost adaugata la loc la prima pornire.

    Idempotenta.
    """
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    for tabel in ('tasks', 'global_tasks'):
        cols = {r[1] for r in cursor.execute(f'PRAGMA table_info({tabel})')}
        if 'data_planificata' not in cols:
            continue
        diferite = cursor.execute(
            f"SELECT COUNT(*) FROM {tabel} "
            f"WHERE TRIM(COALESCE(data_planificata,'')) <> '' "
            f"  AND TRIM(COALESCE(data_scadenta,'')) <> '' "
            f"  AND substr(data_planificata,1,10) <> substr(data_scadenta,1,10)").fetchone()[0]
        cursor.execute(
            f"UPDATE {tabel} SET data_scadenta = substr(data_planificata,1,10) "
            f"WHERE TRIM(COALESCE(data_scadenta,'')) = '' "
            f"  AND TRIM(COALESCE(data_planificata,'')) <> ''")
        mutate = cursor.rowcount
        cursor.execute('DROP INDEX IF EXISTS idx_tasks_planificata')
        cursor.execute('DROP INDEX IF EXISTS idx_global_tasks_planificata')
        cursor.execute(f'ALTER TABLE {tabel} DROP COLUMN data_planificata')
        logger.info('Migration v32->v33: %s — %d data(e) de plan devenite termen, '
                    '%d rand(uri) aveau ambele si difereau (am pastrat termenul)'
                    % (tabel, mutate, diferite))
    conn.commit()
    conn.close()
    logger.info('Migration v32->v33 completed')


def migrate_v33_to_v34():
    """v33 -> v34: taskul are doar FACUT / NEFACUT. Prioritatea pleaca.

    Ion: „in general as scapa si as sterge statusul taskurilor si prioritatea."
    Ales explicit: doar facut / nefacut.

    Statusul era deja mort: in baza reala existau doar `to_do` si `done`, in ambele
    tabele. `in_lucru`, `in_asteptare` si `blocat` erau in selector si in labels.py,
    dar niciun task nu le folosea.

    Prioritatea era completata — dar saturata: 20 din 37 de taskuri de proiect si
    12 din 15 globale erau „urgent". Cand majoritatea e urgenta, cuvantul nu mai
    selecteaza nimic. (Se vedea si inconsecventa `Normal` vs `normal`, semn ca era
    bifata mecanic.) De aceea pleaca, desi nu era ignorata.

    Arhiva: raw/pif-dashboard/2026-07-27-inainte-de-v34/ in vault.
    Idempotenta.
    """
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    for tabel in ('tasks', 'global_tasks'):
        cursor.execute(f"UPDATE {tabel} SET status = 'to_do' "
                       f"WHERE status IS NULL OR status NOT IN ('to_do', 'done')")
        if cursor.rowcount:
            logger.info('Migration v33->v34: %s — %d status(uri) normalizate la to_do'
                        % (tabel, cursor.rowcount))
        cols = {r[1] for r in cursor.execute(f'PRAGMA table_info({tabel})')}
        if 'prioritate' in cols:
            cursor.execute(f'DROP INDEX IF EXISTS idx_{tabel}_prioritate')
            cursor.execute(f'ALTER TABLE {tabel} DROP COLUMN prioritate')
            logger.info(f'Migration v33->v34: dropped {tabel}.prioritate')
    conn.commit()
    conn.close()
    logger.info('Migration v33->v34 completed')


def migrate_v34_to_v35():
    """v34 -> v35: `proiecte.data_finalizare` — ziua in care proiectul s-a inchis.

    Fara ea, v33 tăia perioadele proiectelor finalizate la ZIUA DE AZI, nu la ziua
    inchiderii. Ion a finalizat un proiect pe 29, perioada era 29-30, iar 30 tot
    aparea in calendar: „am finalizat un proiect de ieri dar a mai aparut si pe azi".
    Reperul corect e cand ai inchis, nu cand te uiti.

    Backfill din `updated_at` pentru proiectele deja finalizate — e cea mai buna
    dovada disponibila si se potriveste: proiectul cu motoare extruder avea
    `updated_at = 2026-07-29T16:19`, exact ziua inchiderii.

    Se pune la trecerea pe `finalizat` si se STERGE la redeschidere (vezi
    blueprints/projects.py), ca redeschiderea sa readuca perioadele intacte.

    Idempotenta.
    """
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cols = {r[1] for r in cursor.execute('PRAGMA table_info(proiecte)')}
    if 'data_finalizare' not in cols:
        cursor.execute('ALTER TABLE proiecte ADD COLUMN data_finalizare TEXT')
        cursor.execute("UPDATE proiecte SET data_finalizare = substr(updated_at, 1, 10) "
                       "WHERE status = 'finalizat' "
                       "  AND updated_at IS NOT NULL AND TRIM(updated_at) <> ''")
        logger.info('Migration v34->v35: added proiecte.data_finalizare, '
                    'backfilled %d rand(uri) din updated_at' % cursor.rowcount)
    conn.commit()
    conn.close()
    logger.info('Migration v34->v35 completed')


def migrate_v35_to_v36():
    """v35 -> v36: scoate `pm`, `nr_contract` si `data_incepere` din `proiecte`.

    Ion, intrebat ce se poate sterge din formularul de proiect: „sterge cele 3 puncte".

    Datele au sustinut fiecare:
      - `nr_contract` — 1 rand din 18. O valoare, pe un proiect.
      - `pm` — 4 din 18, si TOATE cele patru aveau paranteze explicative
        („Paul Mandras (inlocuieste…", „Paul-Antim Sima (Service M…"). Semn ca era
        folosit ca notita, nu ca date.
      - `data_incepere` — 5 din 18, si DUBLA prima perioada. Inceputul real al
        proiectului e data primei perioade; Planificatorul cadea deja pe fereastra
        vizibila cand campul era gol, deci pentru 13 proiecte din 18 nu facea nimic.

    In loc de `data_incepere`, banda proiectului se calculeaza din perioade:
    prima zi = MIN(implementari.data_start), ultima = cea mai tarzie zi planificata.

    Arhiva: raw/pif-dashboard/2026-07-30-inainte-de-v36/ in vault.

    Idempotenta.
    """
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cols = {r[1] for r in cursor.execute('PRAGMA table_info(proiecte)')}
    scoase = []
    for col in ('pm', 'nr_contract', 'data_incepere'):
        if col in cols:
            cursor.execute(f'ALTER TABLE proiecte DROP COLUMN {col}')
            scoase.append(col)
    conn.commit()
    conn.close()
    if scoase:
        logger.info('Migration v35->v36: dropped proiecte.%s' % ', proiecte.'.join(scoase))
    logger.info('Migration v35->v36 completed')


def migrate_v36_to_v37():
    """v36 -> v37: tabela `calcule` — calcule din Calculator atasate proiectului.

    Pana acum calculul era efemer: il faceai pe teren, il citeai de pe ecran,
    apoi il retastai in debrief si in PV. Nimic nu ramanea legat de proiect.

    De ce se salveaza JSON inghetat si nu doar intrarile (ca sa recalculam la
    citire): un calcul atasat unui proiect e CONSEMNAREA a ce s-a decis in ziua
    aia. Daca maine se schimba o formula sau se muta un prag, inregistrarea
    veche trebuie sa arate ce a vazut omul atunci, nu ce ar iesi azi. Din acelasi
    motiv se pastreaza si titlul modulului, nu doar id-ul lui.

    Idempotenta.
    """
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS calcule (
            id TEXT PRIMARY KEY,
            proiect_id TEXT NOT NULL,
            titlu TEXT,
            modul_id TEXT,
            modul_titlu TEXT,
            intrari TEXT,
            rezultate TEXT,
            verdicte TEXT,
            stare TEXT,
            nota TEXT,
            created_at TEXT,
            FOREIGN KEY (proiect_id) REFERENCES proiecte(id) ON DELETE CASCADE
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_calcule_proiect ON calcule(proiect_id)')
    conn.commit()
    conn.close()
    logger.info('Migration v36->v37 completed (calcule)')


def migrate_v37_to_v38():
    """v37 -> v38: `global_tasks.sfera` ('munca'|'personal').

    Taskurile personale (in afara jobului) traiesc in aceeasi tabela ca cele de
    munca — o tabela separata ar fi dublat recurenta, subtaskurile (piggy-backed
    pe task_subtasks, fara FK) si cele cinci endpointuri CRUD. Separarea e un
    discriminator, iar REGULA e la citire: fiecare interogare pe global_tasks
    isi declara sfera explicit, si lipsa parametrului inseamna 'munca' —
    personalul e opt-in, nu se poate scurge din omisiune.

    UPDATE-ul de dupa ADD COLUMN e centura de siguranta pentru restaurari care
    au inserat NULL/'' pe o coloana pe care backupul vechi n-o avea.

    Idempotenta.
    """
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(global_tasks)")
    cols = {row[1] for row in cursor.fetchall()}
    if 'sfera' not in cols:
        cursor.execute("ALTER TABLE global_tasks ADD COLUMN sfera TEXT DEFAULT 'munca'")
    cursor.execute("UPDATE global_tasks SET sfera = 'munca' WHERE sfera IS NULL OR TRIM(sfera) = ''")
    conn.commit()
    conn.close()
    logger.info("Migration v37->v38 completed (global_tasks.sfera, default 'munca')")


def migrate_v38_to_v39():
    """v38 -> v39: `implementari.confirmata` — perioada s-a facut, proiectul ramane.

    Ion: „daca dau ca s-a facut in calendar la o implementare nu trebuie sa se
    marcheze ca finalizat proiectul, trebuie sa ramana tot in perioada de
    pregatire. Dupa implementare pot sa mai am de facut pv-uri sau altceva, sau
    poate va mai trebui de facut vizita pe care nu stiu cand va fi."

    Butonul „Da" din panoul zilei raspundea la o intrebare despre PERIOADA („a
    trecut, s-a facut?") inchizand PROIECTUL (`PUT /api/proiecte/<id>`
    `{status: 'finalizat'}`). Doua lucruri diferite pe acelasi buton — si cel
    gresit se auto-ascundea: proiectul inchis iese din „Proiecte fara perioada",
    deci exact vizita urmatoare, cea pe care n-o stii inca, nu mai avea de unde
    sa fie planificata.

    Confirmarea sta acum pe perioada. `necesita_decizie` = a trecut SI n-a fost
    confirmata SI proiectul nu e inchis. Statusul proiectului se schimba doar din
    formularul de proiect, unde langa el sta si „Finalizat pe".

    Fara backfill: 0 inseamna „inca nu s-a raspuns", ceea ce e adevarat pentru
    tot ce exista. Perioadele proiectelor deja inchise nu intreaba oricum —
    `necesita_decizie` le sare dupa status.

    Idempotenta.
    """
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(implementari)")
    cols = {row[1] for row in cursor.fetchall()}
    if 'confirmata' not in cols:
        cursor.execute("ALTER TABLE implementari ADD COLUMN confirmata INTEGER DEFAULT 0")
    # Centura de siguranta pentru restaurari dintr-un backup fara coloana.
    cursor.execute("UPDATE implementari SET confirmata = 0 WHERE confirmata IS NULL")
    conn.commit()
    conn.close()
    logger.info("Migration v38->v39 completed (implementari.confirmata)")


def migrate_v39_to_v40():
    """v39 -> v40: integrarea Google Calendar a plecat — se sterg cheile ei.

    Ion, 2026-08-10: „sterge integrarea google calendar." Taskurile personale se
    sincronizau direct in Google prin OAuth; a ramas fara consumator dupa ce
    butonul a plecat din bara de Taskuri, iar Ion a cerut scoaterea intregii
    integrari.

    DE CE O MIGRARE, si nu doar stergerea codului: `app_settings` tine
    `google_refresh_token` (+ access token, client id/secret). Filtrul din
    `admin.py` care le excludea din backup se relaxeaza odata cu integrarea —
    deci daca randurile ar ramane, ele ar INCEPE sa apara in JSON-ul de backup,
    cu tot cu tokenul de refresh. Se sterg aici, o data, inainte.

    Bonus de igiena: un token care nu mai are cine sa-l foloseasca nu are de ce
    sa stea in baza. Revocarea din contul Google ramane treaba lui Ion — noi nu
    mai avem cu ce s-o cerem, tocmai fiindca stergem creditul.

    Idempotenta: `DELETE ... LIKE` pe o baza fara chei google nu face nimic.
    """
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cursor.execute("DELETE FROM app_settings WHERE key LIKE 'google!_%' ESCAPE '!'")
    sterse = cursor.rowcount
    conn.commit()
    conn.close()
    logger.info("Migration v39->v40 completed (Google Calendar scos; %s chei sterse)", sterse)


def migrate_v40_to_v41():
    """v40 -> v41: `global_tasks.ora` ('HH:MM').

    Ion, 2026-08-17: „imi trebuie si ora sa pot seta pentru taskuri, pana cand
    doar pentru cele personale."

    Contextul: foaia de adaugare are un parser care CITEA deja ora din titlu
    („mâine la 9 revizie pompa"), dar n-avea unde s-o pună — nici `global_tasks`
    nici `tasks` n-aveau coloana. De aceea parserul o raporta si o LASA in titlu:
    un chip de ora ar fi promis o valoare pe care salvarea o arunca. Acum are
    unde, si de aici incolo o si scoate din titlu.

    ORA E SEPARATA DE DATA, si asta e decizia care conteaza. Alternativa —
    `data_scadenta` ca 'YYYY-MM-DD HH:MM' — ar fi trecut prin toate locurile care
    taie primele 10 caractere si compara zile ca TEXT (`zi < today` = restant,
    gruparea pe termen, coloanele Planificatorului). Ar fi mers in cele care taie,
    si s-ar fi rupt tacut in cele care compara intreg.

    NULL = fara ora, si asta NU e acelasi lucru cu '00:00' (miezul nopţii e o oră
    aleasa). De aceea coloana n-are DEFAULT: un task fara ora trebuie sa se
    citeasca drept „nu are", nu drept „are ora 0".

    Idempotenta: `ADD COLUMN` doar cand lipseste. Fara `UPDATE` de curatare, ca la
    `sfera` — acolo era nevoie fiindca valoarea implicita conta ('munca'); aici
    NULL e chiar starea corecta pentru randurile vechi.
    """
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(global_tasks)")
    cols = {row[1] for row in cursor.fetchall()}
    if 'ora' not in cols:
        cursor.execute("ALTER TABLE global_tasks ADD COLUMN ora TEXT")
    conn.commit()
    conn.close()
    logger.info("Migration v40->v41 completed (global_tasks.ora, NULL = fara ora)")


def migrate_v41_to_v42():
    """v41 -> v42: cheile `app_settings` pe care nu le mai citeste niciun cod se sterg.

    Ion, 2026-10-03 („Fă cele 6 puncte", dupa curatenia de dupa retragerea interfetei
    vechi). Ce pleaca, si de ce n-are cine sa le citeasca:
      - `push_*`: cheia VAPID privata si abonamentele telefoanelor; notificarile push au
        plecat odata cu interfata veche (2026-10-03);
      - `plan_departament_url`: planul de departament, scos din plan (2026-10-01);
      - `ics_feed_key`: feedul `.ics` a fost sters, dar cheia (un secret) iesea inca in
        `/api/backup`, deci si in copiile zilnice din Drive;
      - `fault_data_rev`: tabelele de coduri de eroare, sterse in v28.
    Ca la v40 (cheile Google): un secret fara consumator nu are de ce sa stea in baza.

    Idempotenta: un `DELETE` pe chei care lipsesc nu face nimic.
    """
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cursor.execute(
        "DELETE FROM app_settings WHERE key LIKE 'push!_%' ESCAPE '!' "
        "OR key IN ('plan_departament_url', 'ics_feed_key', 'fault_data_rev')")
    sterse = cursor.rowcount
    conn.commit()
    conn.close()
    logger.info("Migration v41->v42 completed (chei app_settings fara cod; %s sterse)", sterse)


def migrate_v42_to_v43():
    """v42 -> v43: tabelele si coloanele ramase fara cod pleaca.

    Ion, 2026-10-03: a ales din inventarul functiilor optiunile «Coloane și tabele fosile» si
    «Importul debrief și clienții». Ce pleaca si de ce nu-l mai foloseste nimic:
      - `task_dependencies` si `tasks.data_start` / `progres` / `is_milestone`: Ganttul de
        proiect, scos pe 2026-08-08 (in backup-ul din 2026-10-03: 0 dependente, 0 taskuri cu
        progres sau reper, 1 cu data_start);
      - `ordine_agenda` pe `tasks` si `global_tasks`: ordinea boardului „Astazi", plecat cu
        interfata veche; Torqa nu o citeste;
      - `calcule`: calculele Calculatorului retras (0 randuri);
      - `proiecte.notify_on_complete`: notificarile push au plecat;
      - `clienti` si cheile `import_debrief:*`: importul de debrief (nefolosit din iulie) a
        plecat cu ruta lui; clientul proiectului ramane textul din `proiecte.client`.
    `implementari.data_start` (perioadele) NU e atins: e alta coloana, cu acelasi nume.

    Ca la v33: `DROP COLUMN` (SQLite >= 3.35) doar unde coloana exista, tabelele cu `DROP TABLE
    IF EXISTS`. Self-heal-urile care le readaugau (v20->v21, v23->v24, v36->v37) si crearea lor
    din `init_db()` au plecat in acelasi commit; altfel ar fi revenit la prima pornire.
    Idempotenta.
    """
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    for tabel in ('task_dependencies', 'calcule', 'clienti'):
        cursor.execute(f'DROP TABLE IF EXISTS {tabel}')
    for tabel, coloane in (('tasks', ('data_start', 'progres', 'is_milestone', 'ordine_agenda')),
                           ('global_tasks', ('ordine_agenda',)),
                           ('proiecte', ('notify_on_complete',))):
        existente = {r[1] for r in cursor.execute(f'PRAGMA table_info({tabel})')}
        for coloana in coloane:
            if coloana in existente:
                cursor.execute(f'ALTER TABLE {tabel} DROP COLUMN {coloana}')
    cursor.execute("DELETE FROM app_settings WHERE key LIKE 'import!_debrief:%' ESCAPE '!'")
    conn.commit()
    conn.close()
    logger.info('Migration v42->v43 completed (Gantt, agenda, calcule, clienti, notify_on_complete)')


def migrate_v43_to_v44():
    """v43 -> v44: etapa 3 din Torqa (ancore de perioada, sabloane, starea proiectului, recurenta
    de la finalizare). Decizia: docs/decizii/2026-10-15-etapa3-ancore-sabloane-stari.md.

      - `tasks.implementare_id` (cheie straina spre `implementari`, `ON DELETE SET NULL`) si
        `tasks.decalaj_zile`: taskul ancorat de o perioada isi tine termenul la `data_start` +
        decalaj. Fara DEFAULT: NULL = taskul nu e ancorat (SQLite cere NULL ca implicit cand
        `ADD COLUMN` poarta `REFERENCES`).
      - `tasks.recurenta_baza` si `global_tasks.recurenta_baza` ('scadenta'|'finalizare'): de la ce
        data se numara aparitia urmatoare. Randurile vechi iau 'scadenta' = comportamentul de pana acum.
      - tabelele `sabloane` si `stari_proiect`.

    Idempotenta: `ADD COLUMN` doar cand lipseste, `CREATE ... IF NOT EXISTS`. Fara backfill.
    """
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(tasks)")
    tcols = {row[1] for row in cursor.fetchall()}
    if 'implementare_id' not in tcols:
        cursor.execute('ALTER TABLE tasks ADD COLUMN implementare_id TEXT '
                       'REFERENCES implementari(id) ON DELETE SET NULL')
    if 'decalaj_zile' not in tcols:
        cursor.execute('ALTER TABLE tasks ADD COLUMN decalaj_zile INTEGER')
    if 'recurenta_baza' not in tcols:
        cursor.execute("ALTER TABLE tasks ADD COLUMN recurenta_baza TEXT NOT NULL DEFAULT 'scadenta'")
    cursor.execute("PRAGMA table_info(global_tasks)")
    gcols = {row[1] for row in cursor.fetchall()}
    if 'recurenta_baza' not in gcols:
        cursor.execute("ALTER TABLE global_tasks ADD COLUMN recurenta_baza TEXT NOT NULL DEFAULT 'scadenta'")
    cursor.execute(SQL_SABLOANE)
    cursor.execute(SQL_STARI_PROIECT)
    cursor.execute(SQL_STARI_PROIECT_INDEX)
    conn.commit()
    conn.close()
    logger.info("Migration v43->v44 completed (ancore, recurenta_baza, sabloane, stari_proiect)")


# Numarul unei oferte Electroglobal in `nr_comanda`: `OF_26_03018`, `OF_26_07123_R1` (revizia).
# „OF 250326E" (alt format) nu se potriveste: nu e sigur ca e o oferta, il completeaza Ion.
_OFERTA_RE = re.compile(r'OF_\d{2}_\d{3,6}(?:_R\d+)?')


def migrate_v44_to_v45():
    """v44 -> v45: `proiecte.nr_oferta`, oferta dupa care s-a dat comanda, separat de PO.
    Decizia: docs/decizii/2026-10-26-nr-oferta.md.

    Completarea se face o singura data, in rularea care adauga coloana: primul `OF_..` din
    `nr_comanda` (la Duplex, `OF_26_07123_R1`; suplimentul ramane doar in `nr_comanda`).
    `nr_comanda` nu se schimba. Rulata din nou (self-heal) pe o baza care are coloana, nu face
    nimic, deci nu suprascrie ce a scris Ion intre timp.
    """
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(proiecte)")
    if 'nr_oferta' in {row[1] for row in cursor.fetchall()}:
        conn.close()
        return
    cursor.execute('ALTER TABLE proiecte ADD COLUMN nr_oferta TEXT')
    completate = 0
    for pid, nr_comanda in cursor.execute(
            "SELECT id, nr_comanda FROM proiecte WHERE nr_comanda IS NOT NULL").fetchall():
        m = _OFERTA_RE.search(nr_comanda or '')
        if m:
            conn.execute('UPDATE proiecte SET nr_oferta = ? WHERE id = ?', (m.group(0), pid))
            completate += 1
    conn.commit()
    conn.close()
    logger.info(f"Migration v44->v45 completed (proiecte.nr_oferta, {completate} completate din nr_comanda)")


def migrate_v45_to_v46():
    """v45 -> v46: tabela `liste`, cu cele doua liste fixe (Munca, Personal).
    Decizia: docs/decizii/2026-10-26-liste.md.

    Aditiva si idempotenta: `CREATE TABLE IF NOT EXISTS` si `INSERT OR IGNORE`. Nu atinge niciun rand
    din alta tabela: `global_tasks.sfera` are deja 'munca' sau 'personal', adica exact id-urile
    listelor fixe.
    """
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cursor.execute(SQL_LISTE)
    asigura_listele_fixe(cursor)
    conn.commit()
    conn.close()
    logger.info("Migration v45->v46 completed (tabela liste, listele fixe munca si personal)")


def migrate_v46_to_v47():
    """v46 -> v47: `implementari.srp_activitate_id` (etapa din Gantt-ul SRP careia ii e sincronizata
    perioada) si `srp_sincron_start` / `srp_sincron_end` (BAZA: intervalul convenit la ultima
    sincronizare). Decizia: docs/decizii/2026-11-18-gantt-srp.md (amendamente).

    Aditiva si idempotenta: trei coloane TEXT nullable, fara valoare implicita, deci niciun rand
    existent nu se schimba (toate raman NULL pana la prima sincronizare reusita). Fiecare coloana se
    adauga doar daca lipseste; rulata pe o baza care le are, nu face nimic.
    """
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(implementari)")
    existente = {row[1] for row in cursor.fetchall()}
    for coloana in COLOANE_SRP:
        if coloana not in existente:
            cursor.execute('ALTER TABLE implementari ADD COLUMN %s TEXT' % coloana)
    conn.commit()
    conn.close()
    logger.info("Migration v46->v47 completed (implementari.srp_activitate_id, srp_sincron_start, srp_sincron_end)")


def migrate_v47_to_v48():
    """v47 -> v48: statusurile impuse in baza (E-015). Strange randurile cu chei vechi sau
    necunoscute in vocabular si pune triggerele care refuza de acum orice alta valoare. Nu adauga
    coloane si nu reconstruieste tabele; idempotenta (`impune_statusurile`)."""
    conn = sqlite3.connect(DATABASE_PATH)
    schimbate = impune_statusurile(conn)
    conn.commit()
    conn.close()
    logger.info("Migration v47->v48 completed (triggere de status; randuri stranse: %s)", schimbate)


def migrate_v48_to_v49():
    """v48 -> v49: tabela `asistent_fir` (firul asistentului, mutat din `uploads/asistent/fir.jsonl`) si indexurile ei. Aditiva si
    idempotenta (`CREATE ... IF NOT EXISTS`): nicio alta tabela nu se schimba si niciun rand nu se muta aici; fisierul vechi se importa la
    pornire, in `blueprints.asistent.importa_fir_vechi`, doar cand tabela e goala."""
    conn = sqlite3.connect(DATABASE_PATH)
    asigura_asistent_fir(conn)
    conn.commit()
    conn.close()
    logger.info("Migration v48->v49 completed (tabela asistent_fir)")


def migrate_v49_to_v50():
    """v49 -> v50: coloana `asistent_fir.loc` si indexul ei, apoi `loc` pe fiecare rand existent, in ordinea firului (aceleasi reguli ca la o
    scriere noua, `blueprints/asistent_loc.py`). Aditiva si idempotenta: o a doua rulare nu atinge niciun rand."""
    conn = sqlite3.connect(DATABASE_PATH)
    asigura_asistent_fir(conn)
    conn.commit()
    conn.close()
    logger.info("Migration v49->v50 completed (asistent_fir.loc)")


def migrate_v50_to_v51():
    """v50 -> v51: tabela `sabloane_stiri` (sabloanele de stiri din Torqa) cu sablonul sistem `stirile-zilei`. Aditiva si idempotenta
    (`CREATE TABLE IF NOT EXISTS`, `INSERT OR IGNORE`): nicio alta tabela nu se atinge. Decizia: docs/decizii/2026-12-10-sabloane-stiri.md."""
    conn = sqlite3.connect(DATABASE_PATH)
    asigura_sabloane_stiri(conn)
    conn.commit()
    conn.close()
    logger.info("Migration v50->v51 completed (tabela sabloane_stiri, sablonul stirile-zilei)")


def migrate_v51_to_v52():
    """v51 -> v52: tabelele `stiri_articole` si `stiri_evidentieri` (cititorul de articole din News). Aditiva si idempotenta (`CREATE ... IF NOT
    EXISTS`): nicio alta tabela nu se atinge si nu se insereaza niciun rand. Decizia: docs/decizii/2026-12-10-reader-articole.md."""
    conn = sqlite3.connect(DATABASE_PATH)
    asigura_stiri_articole(conn)
    conn.commit()
    conn.close()
    logger.info("Migration v51->v52 completed (tabelele stiri_articole, stiri_evidentieri)")


def migrate_v52_to_v53():
    """v52 -> v53: tabela `stiri_citite` (stirile citite din rezultatele zilnice) si triggerul ei. Aditiva si idempotenta (`CREATE ... IF NOT EXISTS`):
    nicio alta tabela nu se atinge si nu se insereaza niciun rand. Decizia: docs/decizii/2026-12-11-stiri-citite.md."""
    conn = sqlite3.connect(DATABASE_PATH)
    asigura_stiri_citite(conn)
    conn.commit()
    conn.close()
    logger.info("Migration v52->v53 completed (tabela stiri_citite)")


def migrate_v53_to_v54():
    """v53 -> v54: tabela `marcaje` (marcaje generice: notele fixate din vault si, mai tarziu, alte tipuri). Aditiva si idempotenta
    (`CREATE TABLE IF NOT EXISTS`): nicio alta tabela nu se atinge si nu se insereaza niciun rand. Decizia: docs/decizii/2026-12-11-marcaje-generice.md."""
    conn = sqlite3.connect(DATABASE_PATH)
    asigura_marcaje(conn)
    conn.commit()
    conn.close()
    logger.info("Migration v53->v54 completed (tabela marcaje)")


def run_migrations():
    """Check current schema version and apply needed migrations"""
    current_version = get_schema_version()

    if current_version < 2:
        migrate_v1_to_v2()
        set_schema_version(2)
        current_version = 2

    if current_version < 3:
        migrate_v2_to_v3()
        set_schema_version(3)
        current_version = 3

    if current_version < 4:
        migrate_v3_to_v4()
        set_schema_version(4)
        current_version = 4

    if current_version < 5:
        migrate_v4_to_v5()
        set_schema_version(5)
        current_version = 5

    if current_version < 6:
        migrate_v5_to_v6()
        set_schema_version(6)
        current_version = 6

    if current_version < 7:
        migrate_v6_to_v7()
        set_schema_version(7)
        current_version = 7

    if current_version < 8:
        migrate_v7_to_v8()
        set_schema_version(8)
        current_version = 8

    if current_version < 9:
        migrate_v8_to_v9()
        set_schema_version(9)
        current_version = 9

    if current_version < 10:
        migrate_v9_to_v10()
        set_schema_version(10)
        current_version = 10

    if current_version < 11:
        migrate_v10_to_v11()
        set_schema_version(11)
        current_version = 11

    if current_version < 12:
        migrate_v11_to_v12()
        set_schema_version(12)
        current_version = 12

    if current_version < 13:
        migrate_v12_to_v13()
        set_schema_version(13)
        current_version = 13

    if current_version < 14:
        migrate_v13_to_v14()
        set_schema_version(14)
        current_version = 14

    if current_version < 15:
        migrate_v14_to_v15()
        set_schema_version(15)
        current_version = 15

    if current_version < 16:
        migrate_v15_to_v16()
        set_schema_version(16)
        current_version = 16

    if current_version < 17:
        migrate_v16_to_v17()
        set_schema_version(17)
        current_version = 17

    if current_version < 18:
        migrate_v17_to_v18()
        set_schema_version(18)
        current_version = 18

    if current_version < 19:
        migrate_v18_to_v19()
        set_schema_version(19)
        current_version = 19

    if current_version < 20:
        migrate_v19_to_v20()
        set_schema_version(20)
        current_version = 20

    if current_version < 21:
        migrate_v20_to_v21()
        set_schema_version(21)
        current_version = 21

    if current_version < 22:
        migrate_v21_to_v22()
        set_schema_version(22)
        current_version = 22

    if current_version < 23:
        migrate_v22_to_v23()
        set_schema_version(23)
        current_version = 23

    if current_version < 24:
        migrate_v23_to_v24()
        set_schema_version(24)
        current_version = 24

    if current_version < 25:
        migrate_v24_to_v25()
        set_schema_version(25)
        current_version = 25

    if current_version < 26:
        migrate_v25_to_v26()
        set_schema_version(26)
        current_version = 26

    if current_version < 27:
        migrate_v26_to_v27()
        set_schema_version(27)
        current_version = 27

    if current_version < 28:
        migrate_v27_to_v28()
        set_schema_version(28)
        current_version = 28

    if current_version < 29:
        migrate_v28_to_v29()
        set_schema_version(29)
        current_version = 29

    if current_version < 30:
        migrate_v29_to_v30()
        set_schema_version(30)
        current_version = 30

    if current_version < 31:
        migrate_v30_to_v31()
        set_schema_version(31)
        current_version = 31

    if current_version < 32:
        migrate_v31_to_v32()
        set_schema_version(32)
        current_version = 32

    if current_version < 33:
        migrate_v32_to_v33()
        set_schema_version(33)
        current_version = 33

    if current_version < 34:
        migrate_v33_to_v34()
        set_schema_version(34)
        current_version = 34

    if current_version < 35:
        migrate_v34_to_v35()
        set_schema_version(35)
        current_version = 35

    if current_version < 36:
        migrate_v35_to_v36()
        set_schema_version(36)
        current_version = 36

    if current_version < 37:
        migrate_v36_to_v37()
        set_schema_version(37)
        current_version = 37

    if current_version < 38:
        migrate_v37_to_v38()
        set_schema_version(38)
        current_version = 38

    if current_version < 39:
        migrate_v38_to_v39()
        set_schema_version(39)
        current_version = 39

    if current_version < 40:
        migrate_v39_to_v40()
        set_schema_version(40)
        current_version = 40

    if current_version < 41:
        migrate_v40_to_v41()
        set_schema_version(41)
        current_version = 41

    if current_version < 42:
        migrate_v41_to_v42()
        set_schema_version(42)
        current_version = 42

    if current_version < 43:
        migrate_v42_to_v43()
        set_schema_version(43)
        current_version = 43

    if current_version < 44:
        migrate_v43_to_v44()
        set_schema_version(44)
        current_version = 44

    if current_version < 45:
        migrate_v44_to_v45()
        set_schema_version(45)
        current_version = 45

    if current_version < 46:
        migrate_v45_to_v46()
        set_schema_version(46)
        current_version = 46

    if current_version < 47:
        migrate_v46_to_v47()
        set_schema_version(47)
        current_version = 47

    if current_version < 48:
        migrate_v47_to_v48()
        set_schema_version(48)
        current_version = 48

    if current_version < 49:
        migrate_v48_to_v49()
        set_schema_version(49)
        current_version = 49

    if current_version < 50:
        migrate_v49_to_v50()
        set_schema_version(50)
        current_version = 50

    if current_version < 51:
        migrate_v50_to_v51()
        set_schema_version(51)
        current_version = 51

    if current_version < 52:
        migrate_v51_to_v52()
        set_schema_version(52)
        current_version = 52

    if current_version < 53:
        migrate_v52_to_v53()
        set_schema_version(53)
        current_version = 53

    if current_version < 54:
        migrate_v53_to_v54()
        set_schema_version(54)
        current_version = 54

    # Self-heal: a backup/restore can leave schema_version at the latest while
    # an earlier migration's structural changes never ran. Re-apply migrations
    # if their structures are missing — all are idempotent.
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='task_subtasks'")
    has_subtask_table = cursor.fetchone() is not None
    cursor.execute("PRAGMA table_info(tasks)")
    tasks_cols = {row[1] for row in cursor.fetchall()}
    has_descriere = 'descriere' in tasks_cols
    has_tasks_recurenta = 'recurenta' in tasks_cols
    has_tasks_updated_at = 'updated_at' in tasks_cols
    cursor.execute("PRAGMA table_info(global_tasks)")
    gt_cols = {row[1] for row in cursor.fetchall()}
    has_gt_recurenta = 'recurenta' in gt_cols
    # Nota: nu mai exista self-heal pentru fault_codes / parametri_master —
    # v28 le sterge intentionat, iar un self-heal le-ar reinvia la fiecare pornire.
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
    existing_tables = {row[0] for row in cursor.fetchall()}
    conn.close()
    if (not has_subtask_table or not has_descriere or not has_tasks_recurenta
            or not has_tasks_updated_at):
        logger.warning("Self-heal: re-running v7->v8 (task_subtasks / tasks.descriere|recurenta|updated_at missing)")
        migrate_v7_to_v8()
    if not has_gt_recurenta:
        logger.warning("Self-heal: re-running v8->v9 (global_tasks.recurenta missing)")
        migrate_v8_to_v9()
    # Fara self-heal pe `ordine_agenda` (v21): a plecat in v43, ca `data_planificata` in v33, si
    # un self-heal pe ea ar readuce coloana la prima pornire de dupa migrare.
    # Aditiv-only: cheia e DOAR pe lipsa coloanei, niciodata pe versiune — nu
    # exista nicio migrare viitoare pe care s-o poata anula (capcanele v32/v33/v36).
    if 'sfera' not in gt_cols:
        logger.warning("Self-heal: re-running v37->v38 (global_tasks.sfera missing)")
        migrate_v37_to_v38()
    # Acelasi motiv si aceeasi forma ca la `sfera`, si e nevoie de el aici cu atat
    # mai mult: un backup luat inainte de v41 restaurat peste o baza cu
    # `schema_version = 41` ar lasa coloana lipsa, iar CRUD-ul ar cadea pe fiecare
    # scriere de task personal — nu la pornire, ci la prima folosire.
    if 'ora' not in gt_cols:
        logger.warning("Self-heal: re-running v40->v41 (global_tasks.ora missing)")
        migrate_v40_to_v41()
    # Fara self-heal pe v23->v24 (Ganttul de proiect): coloanele si `task_dependencies` au plecat
    # in v43.
    # Self-heal-ul pentru `tasks.faza` a plecat odata cu coloana (v32): ar fi
    # readus la loc exact ce tocmai a sters migrarea.
    if 'implementari' not in existing_tables:
        logger.warning("Self-heal: re-running v25->v26 (implementari table missing)")
        migrate_v25_to_v26()
    # Aditiv-only, ca la `sfera`: cheia e DOAR lipsa coloanei. PRAGMA se citeste
    # AICI, nu sus cu celelalte — pe o baza fara tabela ar fi intors multime
    # goala si am fi dat ALTER pe ceva ce heal-ul de deasupra tocmai crea.
    conn_impl = get_db()
    cur_impl = conn_impl.cursor()
    cur_impl.execute("PRAGMA table_info(implementari)")
    impl_cols = {row[1] for row in cur_impl.fetchall()}
    conn_impl.close()
    if 'confirmata' not in impl_cols:
        logger.warning("Self-heal: re-running v38->v39 (implementari.confirmata missing)")
        migrate_v38_to_v39()
    # Fara self-heal pe v36->v37: `calcule` a plecat in v43.
    cursor2 = get_db().cursor()
    cursor2.execute("PRAGMA table_info(proiecte)")
    proiecte_cols = {row[1] for row in cursor2.fetchall()}
    cursor2.connection.close()
    if 'vault_folder' not in proiecte_cols:
        logger.warning("Self-heal: re-running v26->v27 (proiecte.vault_folder missing)")
        migrate_v26_to_v27()

    # Aditiv-only, ca mai sus: cheia e lipsa coloanei/tabelei, nu versiunea. PRAGMA se citeste
    # aici, dupa healul `implementari`, ca sa nu dam ALTER pe ceva ce tocmai s-a creat.
    conn_v44 = get_db()
    cols_t = {row[1] for row in conn_v44.execute("PRAGMA table_info(tasks)")}
    cols_g = {row[1] for row in conn_v44.execute("PRAGMA table_info(global_tasks)")}
    tabele_v44 = {row[0] for row in conn_v44.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    conn_v44.close()
    if (not {'implementare_id', 'decalaj_zile', 'recurenta_baza'} <= cols_t
            or 'recurenta_baza' not in cols_g
            or not {'sabloane', 'stari_proiect'} <= tabele_v44):
        logger.warning("Self-heal: re-running v43->v44 (ancore / recurenta_baza / sabloane / stari_proiect missing)")
        migrate_v43_to_v44()

    # Aditiv-only, ca mai sus: un backup de dinainte de v45 restaurat peste o baza v45 lasa
    # coloana lipsa, iar GET /api/proiecte n-ar mai avea `nr_oferta`.
    conn_v45 = get_db()
    cols_p = {row[1] for row in conn_v45.execute("PRAGMA table_info(proiecte)")}
    conn_v45.close()
    if 'nr_oferta' not in cols_p:
        logger.warning("Self-heal: re-running v44->v45 (proiecte.nr_oferta missing)")
        migrate_v44_to_v45()

    # Aditiv-only, ca mai sus: un backup de dinainte de v46 restaurat peste o baza v46 lasa tabela
    # lipsa. Listele fixe se verifica la FIECARE pornire, nu doar cand lipseste tabela: un restore
    # le goleste (tabela e in TABELE_BACKUP), iar fara ele nicio sfera nu e valida. INSERT OR IGNORE
    # nu atinge iconita si culoarea schimbate de Ion.
    conn_v46 = get_db()
    liste_exista = conn_v46.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='liste'").fetchone() is not None
    conn_v46.close()
    if not liste_exista:
        logger.warning("Self-heal: re-running v45->v46 (tabela liste missing)")
    conn_v46 = get_db()
    conn_v46.execute(SQL_LISTE)
    asigura_listele_fixe(conn_v46)
    conn_v46.commit()
    conn_v46.close()

    # Aditiv-only, ca mai sus: un backup de dinainte de v47 restaurat peste o baza v47 (sau o baza
    # veche urcata cu db-upload) lasa coloana lipsa, iar sincronizarea cu Gantt-ul ar cadea la prima
    # perioada salvata.
    conn_v47 = get_db()
    cols_i = {row[1] for row in conn_v47.execute("PRAGMA table_info(implementari)")}
    conn_v47.close()
    if not set(COLOANE_SRP) <= cols_i:
        logger.warning("Self-heal: re-running v46->v47 (implementari.srp_* missing)")
        migrate_v46_to_v47()

    # v48, la FIECARE pornire si DUPA toate heal-urile de mai sus: o baza veche urcata cu db-upload
    # (sau un heal care reconstruieste o tabela si ii pierde triggerele) ar ramane altfel fara ele.
    # Pe o baza curata nu schimba niciun rand; doar `CREATE TRIGGER IF NOT EXISTS`.
    conn_v48 = get_db()
    impune_statusurile(conn_v48)
    conn_v48.commit()
    conn_v48.close()

    # Aditiv-only, ca mai sus: un db-upload al unei baze de dinainte de v49 lasa firul asistentului fara tabela. `asistent_fir` nu e in
    # TABELE_BACKUP (un restore nu-l atinge), deci doar self-heal-ul il pune la loc, gol; importul din fir.jsonl ruleaza dupa el.
    conn_v49 = get_db()
    asigura_asistent_fir(conn_v49)
    conn_v49.commit()
    conn_v49.close()

    # Aditiv-only, ca mai sus: un db-upload al unei baze de dinainte de v51 sau un restore lasa tabela `sabloane_stiri` fara sablonul
    # sistem; `stirile-zilei` se pune la loc la FIECARE pornire (INSERT OR IGNORE: nu atinge un rand modificat de Ion).
    conn_v51 = get_db()
    asigura_sabloane_stiri(conn_v51)
    conn_v51.commit()
    conn_v51.close()

    # Aditiv-only, ca mai sus: un db-upload al unei baze de dinainte de v52 lasa News fara tabelele de articole si de evidentieri
    # (din v53 intra si in TABELE_BACKUP, dar un backup mai vechi nu le are). `CREATE ... IF NOT EXISTS` la FIECARE pornire; nu schimba niciun rand.
    conn_v52 = get_db()
    asigura_stiri_articole(conn_v52)
    conn_v52.commit()
    conn_v52.close()

    # Aditiv-only, ca mai sus: un db-upload al unei baze de dinainte de v53 lasa News fara `stiri_citite`, iar un `DROP TABLE asistent_fir` (un
    # self-heal care il reface) lasa tabela fara trigger. `CREATE ... IF NOT EXISTS` la FIECARE pornire, dupa self-heal-ul firului (v49); nu schimba niciun rand.
    conn_v53 = get_db()
    asigura_stiri_citite(conn_v53)
    conn_v53.commit()
    conn_v53.close()

    # Aditiv-only, ca mai sus: un db-upload al unei baze de dinainte de v54 lasa Torqa fara `marcaje` (fixarile din vault). `CREATE TABLE IF NOT
    # EXISTS` la FIECARE pornire; nu schimba niciun rand.
    conn_v54 = get_db()
    asigura_marcaje(conn_v54)
    conn_v54.commit()
    conn_v54.close()

    if current_version == SCHEMA_VERSION:
        logger.info(f"Database schema is up to date (v{SCHEMA_VERSION})")
    else:
        logger.info(f"Database migrated to v{SCHEMA_VERSION}")


def init_db():
    conn = get_db()
    cursor = conn.cursor()

    # Create schema_version table first
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS schema_version (
            version INTEGER PRIMARY KEY
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS proiecte (
            id TEXT PRIMARY KEY,
            tip TEXT NOT NULL,
            nume TEXT NOT NULL,
            client TEXT,
            locatie TEXT,
            echipament_principal TEXT,
            producator TEXT,
            cod_proiect TEXT,
            folder_server TEXT,
            data_crearii TEXT,
            status TEXT DEFAULT 'pregatire',
            data_finalizare TEXT,
            observatii TEXT,
            nr_comanda TEXT,
            nr_oferta TEXT,
            service_before TEXT,
            service_after TEXT,
            confirmat_client INTEGER DEFAULT 0,
            client_nume_confirmare TEXT,
            created_at TEXT,
            updated_at TEXT,
            vault_folder TEXT
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS tasks (
            id TEXT PRIMARY KEY,
            proiect_id TEXT NOT NULL,
            titlu TEXT NOT NULL,
            status TEXT DEFAULT 'to_do',
            data_scadenta TEXT,
            data_finalizare TEXT,
            ordine INTEGER DEFAULT 0,
            created_at TEXT,
            -- Ancora de perioada (v44): NULL = taskul nu e ancorat.
            implementare_id TEXT REFERENCES implementari(id) ON DELETE SET NULL,
            decalaj_zile INTEGER,
            recurenta_baza TEXT NOT NULL DEFAULT 'scadenta',
            FOREIGN KEY (proiect_id) REFERENCES proiecte(id) ON DELETE CASCADE
        )
    ''')

    # `task_dependencies` (Ganttul de proiect) si `clienti` nu se mai creeaza aici: v43 le-a scos,
    # iar un `CREATE TABLE IF NOT EXISTS` la fiecare pornire le-ar fi readus goale. Pe o baza noua
    # le creeaza tot migrarile vechi (v1->v2 `clienti`, v23->v24 `task_dependencies`), iar v43
    # le sterge la capatul lantului.
    # Perioade de implementare per proiect (separate de taskuri): Site / Sediu EGB.
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS implementari (
            id TEXT PRIMARY KEY,
            proiect_id TEXT NOT NULL,
            data_start TEXT,
            data_sfarsit TEXT,
            locatie TEXT DEFAULT 'site',
            faza TEXT DEFAULT 'implementare',
            eticheta TEXT,
            ordine INTEGER DEFAULT 0,
            -- „S-a facut?" e despre PERIOADA, nu despre proiect (v39).
            confirmata INTEGER DEFAULT 0,
            created_at TEXT,
            -- v47: etapa din Gantt-ul SRP si baza sincronizarii (blueprints/echipa.py).
            srp_activitate_id TEXT,
            srp_sincron_start TEXT,
            srp_sincron_end TEXT,
            FOREIGN KEY (proiect_id) REFERENCES proiecte(id) ON DELETE CASCADE
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS global_tasks (
            id TEXT PRIMARY KEY,
            titlu TEXT NOT NULL,
            descriere TEXT,
            status TEXT DEFAULT 'to_do',
            categorie TEXT DEFAULT 'General',
            data_scadenta TEXT,
            data_finalizare TEXT,
            created_at TEXT,
            updated_at TEXT,
            recurenta_baza TEXT NOT NULL DEFAULT 'scadenta'
        )
    ''')

    # Generic key/value app settings (Obsidian vault path, future config).
    # Created with IF NOT EXISTS so it always exists without a dedicated migration.
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY,
            value TEXT,
            updated_at TEXT
        )
    ''')

    # Lightweight subtasks (checklist items) under a project task.
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS task_subtasks (
            id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL,
            titlu TEXT NOT NULL,
            done INTEGER DEFAULT 0,
            ordine INTEGER DEFAULT 0,
            created_at TEXT,
            FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
        )
    ''')

    # v44: sabloane de lucrare si jurnalul starii proiectului.
    cursor.execute(SQL_SABLOANE)
    cursor.execute(SQL_STARI_PROIECT)
    cursor.execute(SQL_STARI_PROIECT_INDEX)

    # v46: listele de taskuri globale. Randurile fixe le pun migrarea v45->v46 si self-heal-ul din run_migrations.
    cursor.execute(SQL_LISTE)

    # v49: firul asistentului.
    asigura_asistent_fir(conn)

    # v51: sabloanele de stiri, cu sablonul sistem.
    asigura_sabloane_stiri(conn)

    # v52: articolele si evidentierile din News.
    asigura_stiri_articole(conn)

    # v53: stirile citite din rezultatele zilnice (dupa `asistent_fir`: triggerul se leaga de el).
    asigura_stiri_citite(conn)

    # v54: marcajele generice (fixarile din vault si, mai tarziu, alte tipuri).
    asigura_marcaje(conn)

    # Create indexes
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_proiecte_status ON proiecte(status)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_proiecte_producator ON proiecte(producator)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_proiecte_tip ON proiecte(tip)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_tasks_proiect_id ON tasks(proiect_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_global_tasks_status ON global_tasks(status)')
    # `idx_task_subtasks_task_id` NU se mai creeaza aici. Pe o baza noua, v18->v19
    # reconstruieste `task_subtasks` (DROP + RENAME) imediat dupa, deci indexul pus
    # aici murea odata cu tabela, iar a DOUA pornire a serverului il punea la loc —
    # schema difera intre prima si a doua pornire (prins de teste/test_migrari.py,
    # 2026-09-28). E oricum redundant: v19 creeaza `idx_task_subtasks_task` pe
    # `(task_id, ordine)`, care acopera orice cautare dupa `task_id`. Bazele vechi
    # il pastreaza; nu strica nimic.

    conn.commit()
    conn.close()

    # Run migrations after init to ensure schema is up to date
    run_migrations()

def row_to_dict(row):
    if row is None:
        return None
    return dict(row)

if __name__ == '__main__':
    init_db()
    print(f"Database initialized at: {DATABASE_PATH}")
