# Firul asistentului in SQLite (etapa 4 din planul Torq, decizia docs/decizii/2026-11-29-fir-sqlite.md).
# Inainte statea in `uploads/asistent/fir.jsonl`, rescris intreg (atomic, sub o blocare globala) la fiecare schimbare. Acum un mesaj e un
# rand din `asistent_fir` (schema: `database.SQL_ASISTENT_FIR`), iar o scriere atinge doar randurile schimbate.
#
# Forma ramane cea de dinainte: randul din fir e un dict cu aceleasi chei ca in `fir.jsonl` (`asistent._mesaj` il citeste neschimbat), cu
# `rev` pus din coloana lui. Documentul JSON din `rand` nu poarta `rev` (coloana e sursa unica); coloanele din jurul lui sunt derivate din
# el la fiecare scriere (`coloane`) si exista doar pentru indexuri.
#
# Concurenta: fara `flock`. O scriere ia blocarea de scriere a SQLite (`BEGIN IMMEDIATE`), face cateva INSERT/UPDATE pe cheie si inchide
# (`COMMIT`): tranzactie scurta, serializata de SQLite intre firele si procesele gunicorn (2 workeri x 16 fire); asteptarea maxima e
# `timeout`-ul conexiunii (5 s), apoi `sqlite3.OperationalError` (ruta raspunde 500). Citirile (WAL) nu blocheaza si nu sunt blocate. Reteaua
# nu se atinge niciodata cu o tranzactie deschisa.
#
# `rev`: cum era in v1.9, numar crescator (milisecundele ceasului, dar niciodata sub cel mai mare `rev` din fir + 1). Diferenta: nu se mai
# calculeaza o amprenta pe randurile firului ca sa se afle ce s-a schimbat; ruta spune ce rand a atins (`adauga`, `salveaza`), iar la inchiderea
# tranzactiei randurile atinse (si orice rand ramas cu `rev` 0) primesc `rev` in ordinea firului.

import contextlib
import hashlib
import json
import logging
import os
import sqlite3

import database
from blueprints import asistent_loc

logger = logging.getLogger('pif_dashboard')

MAX_RANDURI_FIR = asistent_loc.PLAFON_CHAT              # plafonul `chat`; fiecare alt `loc` tine 300 (`asistent_loc.PLAFOANE`, v1.14)
FIR_IN_VEDERE = 100
RANDURI_CU_AMPRENTA = 2 * FIR_IN_VEDERE            # doar pentru `amprenta` (exportul spre fir.jsonl): cate randuri de la coada o poarta
TIPURI_INTREBARE = ('intrebare', 'asteapta')       # mesajele asistentului cu `optiuni`: cat n-au `raspuns`, nu cad la plafon
STARI_DESCHISE = ('nou', 'preluat')                # mesajele lui Ion cu munca deschisa: nu cad la plafon

_COLOANE_SELECT = 'rand, rev'
_ASIGURAT = {'cheie': None}


# --------------------------------------------------------------------------- conexiune

def conexiune(partajabila=False):
    """Conexiune noua la baza aplicatiei (cu PRAGMA-urile din `database.get_db`), cu tabela firului asigurata. Baza poate fi inlocuita
    sub procesul care ruleaza (`/api/admin/db-upload` pune alt fisier, deci alt inode): atunci tabela si indexurile se verifica din nou,
    o data, ca firul sa nu dea 500 pana la urmatoarea repornire. `partajabila`: conexiunea unui flux SSE, care poate fi inchisa din alt fir."""
    conn = database.get_db(check_same_thread=not partajabila)
    try:
        st = os.stat(database.DATABASE_PATH)
        cheie = (database.DATABASE_PATH, st.st_dev, st.st_ino)
    except OSError:
        cheie = None
    if cheie is None or _ASIGURAT['cheie'] != cheie:
        try:
            database.asigura_asistent_fir(conn)
            conn.commit()
        except BaseException:
            conn.close()
            raise
        _ASIGURAT['cheie'] = cheie
    return conn


@contextlib.contextmanager
def snapshot(conn):
    """Citirile din bloc, pe o conexiune deschisa, sunt o singura tranzactie de citire (WAL): vad starea de la prima citire, orice ar scrie
    altii intre timp, ca doua interogari sa nu descrie doua momente. Tranzactia se inchide la iesire (nu se scrie nimic)."""
    conn.execute('BEGIN')
    try:
        yield conn
    finally:
        with contextlib.suppress(sqlite3.Error):
            conn.rollback()


@contextlib.contextmanager
def citire(partajabila=False, snapshot_=False):
    """O conexiune de citire, inchisa la iesire. `snapshot_`: vezi `snapshot`."""
    conn = conexiune(partajabila)
    try:
        if snapshot_:
            with snapshot(conn):
                yield conn
        else:
            yield conn
    finally:
        with contextlib.suppress(Exception):
            conn.close()


# --------------------------------------------------------------------------- randul

def deschisa(r):
    """Intrebarea asistentului (`intrebare`/`asteapta`) care n-a primit inca raspuns."""
    return r.get('cine') == 'asistent' and r.get('tip') in TIPURI_INTREBARE and not r.get('raspuns')


def _intreg(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def coloane(r):
    """Coloanele derivate din documentul unui mesaj, in ordinea `(id, ts, cine, tip, stare, conversatie, n, deschisa, loc)`."""
    conv = r.get('conversatie')
    return (r['id'], r.get('ts') if isinstance(r.get('ts'), str) else None, r.get('cine') if isinstance(r.get('cine'), str) else None,
            r.get('tip') if isinstance(r.get('tip'), str) else None, r.get('stare') if isinstance(r.get('stare'), str) else None,
            conv if isinstance(conv, str) else None, _intreg(r.get('n')), 1 if deschisa(r) else 0,
            r.get('loc') if r.get('loc') in asistent_loc.LOCURI else None)


def _document(r):
    """JSON-ul de pus in `rand`: mesajul fara `rev` (coloana lui) si fara `_h` (amprenta vechiului fir.jsonl, nefolosita)."""
    return json.dumps({k: v for k, v in r.items() if k not in ('rev', '_h')}, ensure_ascii=False)


def _din_rand(rand, rev):
    try:
        r = json.loads(rand)
    except (ValueError, RecursionError):
        logger.warning('Asistent: un rand din asistent_fir are documentul ilizibil; se ignora', exc_info=True)
        return None
    if not isinstance(r, dict) or not isinstance(r.get('id'), str):
        logger.warning('Asistent: un rand din asistent_fir are alta forma decat un mesaj; se ignora')
        return None
    r['rev'] = rev
    return r


def _randuri(cursor):
    return [r for r in (_din_rand(a, b) for a, b in cursor.fetchall()) if r is not None]


def amprenta(r):
    """Amprenta continutului unui mesaj, fara `rev` si `_h` (cea din v1.9: `_h` din fir.jsonl). Doar exportul spre fir.jsonl o scrie."""
    brut = {k: v for k, v in r.items() if k not in ('rev', '_h')}
    return hashlib.sha1(json.dumps(brut, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()[:12]


# --------------------------------------------------------------------------- citiri (fara tranzactie)

def max_rev(conn):
    """Cel mai mare `rev` din fir (0 cand firul e gol). Indexat: un singur pas in b-tree; asta citeste fluxul SSE la fiecare tact."""
    return conn.execute('SELECT COALESCE(MAX(rev), 0) FROM asistent_fir').fetchone()[0]


def numara(conn):
    return conn.execute('SELECT COUNT(*) FROM asistent_fir').fetchone()[0]


def fereastra(conn, n=FIR_IN_VEDERE, dupa=None, locuri=None):
    """Ultimele `n` mesaje ale firului (dupa pozitie), in ordinea firului. `dupa` (intreg): doar cele cu `rev` mai mare. `locuri` (v1.14,
    tuplu de valori `loc`): fereastra se ia doar din mesajele cu acele locuri (ultimele `n` dintre ele), nu din tot firul."""
    if locuri:
        sql = ('SELECT rand, rev FROM (SELECT pos, rand, rev FROM asistent_fir WHERE loc IN (%s) ORDER BY pos DESC LIMIT ?)'
               % ','.join('?' * len(locuri)))
        arg = list(locuri) + [n]
    else:
        sql = 'SELECT rand, rev FROM (SELECT pos, rand, rev FROM asistent_fir ORDER BY pos DESC LIMIT ?)'
        arg = [n]
    if dupa is not None:
        sql += ' WHERE rev > ?'
        arg.append(dupa)
    return _randuri(conn.execute(sql + ' ORDER BY pos', arg))


def toate(conn):
    """Tot firul, in ordine. Pentru export si teste; rutele citesc `fereastra` sau un rand."""
    return _randuri(conn.execute('SELECT rand, rev FROM asistent_fir ORDER BY pos'))


def rand_dupa_id(conn, id_):
    """Mesajul cu id-ul dat, sau None."""
    rand = _randuri(conn.execute('SELECT rand, rev FROM asistent_fir WHERE id = ?', (id_,)))
    return rand[0] if rand else None


def exista(conn, id_):
    return conn.execute('SELECT 1 FROM asistent_fir WHERE id = ?', (id_,)).fetchone() is not None


def ids(conn):
    return {a for (a,) in conn.execute('SELECT id FROM asistent_fir')}


def noi_ion(conn):
    """Mesajele lui Ion cu stare `nou`, in ordinea firului (ce preia conducatorul)."""
    return _randuri(conn.execute("SELECT rand, rev FROM asistent_fir WHERE cine = 'ion' AND stare = 'nou' ORDER BY pos"))


def ale_asistentului(conn):
    """Mesajele asistentului, in ordinea firului. Pentru cautari rare dupa campuri care n-au coloana (`item_id`)."""
    return _randuri(conn.execute("SELECT rand, rev FROM asistent_fir WHERE cine = 'asistent' ORDER BY pos"))


def urme_ion(conn, tip, id_, titlu, limita):
    """v1.25: mesajele lui Ion (din orice `loc`) al caror `ref` are `tip` si `id` exact ca cele date, si `titlu` exact cand e dat (`stiri`: toate
    stirile editiei au acelasi `id`, deci se deosebesc dupa titlu). Intoarce `(total, randuri)`: cate se potrivesc in tot firul si cele mai noi
    `limita`, cele mai noi intai. Doar interogari parametrizate; `json_extract` pe documentul din `rand` (fara coloana, fara index nou)."""
    unde = "cine = 'ion' AND json_extract(rand, '$.ref.tip') = ? AND json_extract(rand, '$.ref.id') = ?"
    arg = [tip, id_]
    if titlu is not None:
        unde += " AND json_extract(rand, '$.ref.titlu') = ?"
        arg.append(titlu)
    total = conn.execute('SELECT COUNT(*) FROM asistent_fir WHERE ' + unde, arg).fetchone()[0]
    randuri = _randuri(conn.execute('SELECT rand, rev FROM asistent_fir WHERE %s ORDER BY pos DESC LIMIT ?' % unde, arg + [limita]))
    return total, randuri


def raspunsuri_la(conn, ids):
    """Mesajele asistentului cu `raspuns_la` in `ids` (raspunsuri, rezultate, linii `lucreaza` etc.), in ordinea firului."""
    ids = list(ids)
    if not ids:
        return []
    return _randuri(conn.execute(
        "SELECT rand, rev FROM asistent_fir WHERE cine = 'asistent' AND json_extract(rand, '$.raspuns_la') IN (%s) ORDER BY pos" % ','.join('?' * len(ids)),
        ids))


def deschise_ion(conn, n=FIR_IN_VEDERE):
    """Id-urile mesajelor lui Ion `nou` sau `preluat` dintre ultimele `n` (cele care pot primi text live)."""
    return {a for (a,) in conn.execute(
        "SELECT id FROM (SELECT pos, id, cine, stare FROM asistent_fir ORDER BY pos DESC LIMIT ?) "
        "WHERE cine = 'ion' AND stare IN ('nou', 'preluat')", (n,))}


def ts_recente(conn, de_la, voce):
    """`ts`-urile mesajelor mai noi sau egale cu `de_la` (sir ISO, comparat ca text, deci doar un prefiltru larg: apelantul parseaza si
    taie exact). `voce` False: mesajele lui Ion obisnuite (fara `conversatie`); True: randurile transcrierii vocale."""
    if voce:
        cursor = conn.execute('SELECT ts FROM asistent_fir WHERE conversatie IS NOT NULL AND ts >= ?', (de_la,))
    else:
        cursor = conn.execute("SELECT ts FROM asistent_fir WHERE cine = 'ion' AND conversatie IS NULL AND ts >= ?", (de_la,))
    return [a for (a,) in cursor]


def conversatii_existente(conn, perechi):
    """Subsetul perechilor `(conversatie, n)` care sunt deja in fir."""
    gasite = set()
    for conversatie, n in perechi:
        if conn.execute('SELECT 1 FROM asistent_fir WHERE conversatie = ? AND n = ? LIMIT 1', (conversatie, n)).fetchone():
            gasite.add((conversatie, n))
    return gasite


# --------------------------------------------------------------------------- scriere

class Tranzactie:
    """O scriere pe fir, deschisa de `scrie()`. Mesajele se citesc cu `rand()`, se modifica pe loc si se declara cu `salveaza()`; unul nou
    se declara cu `adauga()`. Nimic nu e vizibil celorlalti pana la `COMMIT`-ul de la iesirea din `with`."""

    def __init__(self, conn, acum_ms, maxim, matura, stampileaza, taie):
        self.conn, self.acum_ms, self.matura = conn, acum_ms, matura
        self.plafoane = dict(asistent_loc.PLAFOANE) if maxim is None else dict(maxim)       # {loc: cate mesaje tine firul pe el}
        self.stampileaza, self.taie = stampileaza, taie
        self.pastreaza = set()                      # id-uri care nu cad la plafon in scrierea asta (intrebarea la care s-a raspuns)
        self.inserate = False
        self.atins = False
        self.rev_vechi = 0                          # cel mai mare `rev` pe care l-au avut randurile rescrise (nu mai e in tabela, cu `rev` 0)

    # citiri in tranzactie (vad propriile scrieri)
    def rand(self, id_):
        return rand_dupa_id(self.conn, id_)

    def exista(self, id_):
        return exista(self.conn, id_)

    def id_nou(self, generator):
        """Un id care nu e in fir (`generator()` da candidati, ex. `m_` + 3 octeti hex)."""
        while True:
            id_ = generator()
            if not self.exista(id_):
                return id_

    # scrieri
    def adauga(self, r, ignora_duplicat=False):
        """Adauga mesajul la sfarsitul firului. `r['rev']` (daca e un intreg > 0) se pastreaza (importul fir.jsonl); altfel randul primeste `rev` la
        inchidere. True cand s-a scris, False cand `id` exista deja si `ignora_duplicat` e adevarat."""
        rev = r.get('rev') if isinstance(r.get('rev'), int) and not isinstance(r.get('rev'), bool) and r.get('rev') > 0 else 0
        self._pune_loc(r)
        try:
            self.conn.execute('INSERT INTO asistent_fir (id, ts, cine, tip, stare, conversatie, n, deschisa, loc, rev, rand) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                              coloane(r) + (rev, _document(r)))
        except sqlite3.IntegrityError:
            if ignora_duplicat:
                return False
            raise
        self.inserate = self.atins = True
        return True

    def salveaza(self, r):
        """Scrie din nou un mesaj existent (cel citit cu `rand()`, modificat). Randul primeste `rev` nou la inchidere."""
        self._pune_loc(r)                            # un rand cu `loc` il pastreaza; unul fara (nu mai exista dupa v50) il primeste acum
        cur = self.conn.execute('UPDATE asistent_fir SET ts = ?2, cine = ?3, tip = ?4, stare = ?5, conversatie = ?6, n = ?7, deschisa = ?8, '
                                'loc = ?9, rev = 0, rand = ?10 WHERE id = ?1', coloane(r) + (_document(r),))
        if cur.rowcount != 1:
            raise LookupError('mesajul %s nu mai e in fir' % r['id'])
        self.rev_vechi = max(self.rev_vechi, r.get('rev') if isinstance(r.get('rev'), int) else 0)
        self.atins = True

    def _pune_loc(self, r):
        """`loc` al mesajului, in dictul lui: cel pus de ruta (explicit, deja validat) sau cel hotarat de reguli (`asistent_loc.clasifica`),
        citind firul de pe conexiunea tranzactiei. Un `loc` care nu e din `LOCURI` (un rand vechi, un import) se hotaraste din nou."""
        if r.get('loc') not in asistent_loc.LOCURI:
            r['loc'] = asistent_loc.clasifica_in_baza(self.conn, r)

    # inchiderea
    def _taie(self):
        """Plafonul, PE FIECARE `loc` (`chat` 500, celelalte 300; v1.14): peste plafon cad intai cele mai vechi mesaje TERMINATE ale locului
        (ale asistentului si ale lui Ion deja gata/eroare), apoi, daca nu ajunge, cele mai vechi ale lui oricare ar fi (doar cu plafonul plin de
        mesaje deschise, adica un asistent mort de zeci de ore). Munca deschisa nu cade intai: mesajele lui Ion `nou`/`preluat` si intrebarile
        fara raspuns; `pastreaza` = id-uri care nu cad in scrierea asta. Mesajul abia adaugat (ultima pozitie) nu cade niciodata. Un loc care
        umple firul nu scoate mesaje din alt loc. Intoarce cate randuri au cazut."""
        numarate = dict(self.conn.execute('SELECT loc, COUNT(*) FROM asistent_fir WHERE loc IS NOT NULL GROUP BY loc').fetchall())
        ultimul = None
        de_sters = []
        for loc, plafon in self.plafoane.items():
            exces = numarate.get(loc, 0) - plafon
            if exces <= 0:
                continue
            if ultimul is None:
                ultimul = self.conn.execute('SELECT MAX(pos) FROM asistent_fir').fetchone()[0]
            ale_locului = []
            for pos, id_ in self.conn.execute("SELECT pos, id FROM asistent_fir WHERE loc = ? AND pos < ? AND COALESCE(stare, '') NOT IN ('nou', 'preluat') "
                                              "AND deschisa = 0 ORDER BY pos", (loc, ultimul)):
                if len(ale_locului) >= exces:
                    break
                if id_ not in self.pastreaza:
                    ale_locului.append(pos)
            ramas = exces - len(ale_locului)
            if ramas > 0:
                logger.warning('Asistent: locul %s are %d mesaje neprocesate peste plafonul de %d; cad cele mai vechi', loc, numarate[loc], plafon)
                deja = set(ale_locului)
                for (pos,) in self.conn.execute('SELECT pos FROM asistent_fir WHERE loc = ? AND pos < ? ORDER BY pos', (loc, ultimul)):
                    if ramas <= 0:
                        break
                    if pos not in deja:
                        ale_locului.append(pos)
                        ramas -= 1
            de_sters += ale_locului
        if de_sters:
            self.conn.executemany('DELETE FROM asistent_fir WHERE pos = ?', [(p,) for p in de_sters])
        return len(de_sters)

    def _stampileaza(self):
        """Pune `rev` pe fiecare rand ramas cu 0 (cele scrise acum si cele de dinaintea lui v1.9), in ordinea firului: `rev` = max(milisecundele
        ceasului, cel mai mare `rev` din fir) + 1, +2, ... Ramane crescator si cand ceasul se da inapoi sau doua scrieri cad in aceeasi milisecunda."""
        pozitii = [p for (p,) in self.conn.execute('SELECT pos FROM asistent_fir WHERE rev = 0 ORDER BY pos')]
        if not pozitii:
            return
        rev = max(self.acum_ms, max_rev(self.conn), self.rev_vechi)
        legate = []
        for pos in pozitii:
            rev += 1
            legate.append((rev, pos))
        self.conn.executemany('UPDATE asistent_fir SET rev = ? WHERE pos = ?', legate)

    def inchide(self):
        """Taie la plafon, stampileaza si matura fisierele fara mesaj; apelat de `scrie()` inainte de `COMMIT`. Maturarea (`matura(ids)`)
        ruleaza cat tranzactia tine blocarea de scriere, ca un PUT de detalii sa nu poata lasa un fisier fara mesaj (v1.2)."""
        if not self.atins:                           # nicio scriere: nimic de taiat, de stampilat sau de matura
            return
        taiate = self._taie() if self.taie else 0
        if self.stampileaza:
            self._stampileaza()
        if self.matura is not None and (self.inserate or taiate):
            self.matura(ids(self.conn))


@contextlib.contextmanager
def scrie(acum_ms, maxim=None, matura=None, stampileaza=True, taie=True):
    """O tranzactie de scriere (`BEGIN IMMEDIATE`: o singura scriere odata, pe tot serverul). La iesire normala (si cu `return` din bloc):
    plafon, `rev`, maturarea fisierelor de detalii, `COMMIT`; la orice exceptie: `ROLLBACK` si exceptia merge mai departe. `stampileaza=False`
    si `taie=False` sunt pentru import si pentru testele care pun in fir randuri de dinaintea lui v1.9."""
    conn = conexiune()
    try:
        conn.execute('BEGIN IMMEDIATE')
        t = Tranzactie(conn, acum_ms, maxim, matura, stampileaza, taie)
        yield t
        t.inchide()
        conn.commit()
    except BaseException:
        with contextlib.suppress(sqlite3.Error):
            conn.rollback()
        raise
    finally:
        with contextlib.suppress(Exception):
            conn.close()


# --------------------------------------------------------------------------- export spre fir.jsonl (cale de intoarcere)

def export_jsonl(conn):
    """Firul in formatul vechi `fir.jsonl`, ca bytes: un obiect JSON pe linie, in ordinea firului, cu `rev` si, pe ultimele RANDURI_CU_AMPRENTA,
    `_h` (amprenta de la v1.9). Un cod de dinaintea mutarii in SQLite il citeste fara sa mai schimbe `rev`-ul vreunui rand."""
    randuri = toate(conn)
    prag = len(randuri) - RANDURI_CU_AMPRENTA
    linii = []
    for ix, r in enumerate(randuri):
        if ix >= prag:
            r['_h'] = amprenta(r)
        linii.append(json.dumps(r, ensure_ascii=False) + '\n')
    return ''.join(linii).encode('utf-8')
