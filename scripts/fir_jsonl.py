#!/usr/bin/env python
"""Firul asistentului: tabela `asistent_fir` -> `fir.jsonl` (calea de intoarcere dupa v49).

Din v49 firul asistentului sta in baza (decizia docs/decizii/2026-11-29-fir-sqlite.md), iar `uploads/asistent/fir.jsonl` a ramas ca
`fir.jsonl.bak`. Daca se revine la codul de dinaintea v49, firul de dupa urcare nu e in `.bak`: se exporta din tabela, in formatul vechi
(un obiect JSON pe linie, cu `rev` si `_h`), ca mesajele scrise intre timp sa nu se piarda.

    python scripts/fir_jsonl.py export [--db CALE] [--out CALE] [--forta]
    python scripts/fir_jsonl.py status [--db CALE]

`export` citeste baza fara drept de scriere (poate rula si cu serverul pornit, dar un export facut inainte de oprire nu include mesajele de
dupa el), scrie atomic, cu drepturi 600, si refuza sa suprascrie un fisier existent fara `--forta`. Implicit: baza si directorul de
fisiere ale aplicatiei (`PIF_DB_PATH`, `PIF_UPLOAD_FOLDER`).
"""

import argparse
import os
import sqlite3
import sys
import tempfile

RADACINA = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RADACINA not in sys.path:
    sys.path.insert(0, RADACINA)


def _deschide(cale):
    """Baza, deschisa fara drept de scriere (`query_only`): nu creeaza fisierul si nu atinge schema. O conexiune normala, nu `mode=ro`: o baza
    in WAL fara fisierele -wal/-shm (serverul oprit) nu se poate deschide doar pentru citire."""
    if not os.path.isfile(cale):
        raise SystemExit('baza nu exista: %s' % cale)
    conn = sqlite3.connect(cale)
    conn.execute('PRAGMA query_only = ON')
    return conn


def export(db, out, forta=False):
    """Scrie firul din `db` in `out`; intoarce numarul de mesaje. SystemExit cu mesaj la o baza fara tabela sau la un `out` existent."""
    from blueprints import asistent_fir
    conn = _deschide(db)
    try:
        try:
            octeti = asistent_fir.export_jsonl(conn)
        except sqlite3.OperationalError as e:
            raise SystemExit('nu se poate citi asistent_fir din %s: %s' % (db, e))
    finally:
        conn.close()
    if os.path.exists(out) and not forta:
        raise SystemExit('%s exista deja; --forta il suprascrie (dupa ce l-ai copiat)' % out)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='fir.jsonl.', suffix='.tmp', dir=os.path.dirname(os.path.abspath(out)))
    try:
        with os.fdopen(fd, 'wb') as fh:
            fh.write(octeti)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, out)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return octeti.count(b'\n')


def status(db):
    """(randuri, cel mai mare rev) din tabela, sau None cand baza n-are tabela."""
    conn = _deschide(db)
    try:
        try:
            return conn.execute('SELECT COUNT(*), COALESCE(MAX(rev), 0) FROM asistent_fir').fetchone()
        except sqlite3.OperationalError:
            return None
    finally:
        conn.close()


def main(argv=None):
    import database
    from utils import UPLOAD_FOLDER
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='comanda', required=True)
    e = sub.add_parser('export', help='tabela -> fir.jsonl')
    e.add_argument('--db', default=database.DATABASE_PATH)
    e.add_argument('--out', default=os.path.join(UPLOAD_FOLDER, 'asistent', 'fir.jsonl'))
    e.add_argument('--forta', action='store_true', help='suprascrie --out daca exista')
    s = sub.add_parser('status', help='cate mesaje are tabela')
    s.add_argument('--db', default=database.DATABASE_PATH)
    a = ap.parse_args(argv)
    if a.comanda == 'export':
        n = export(a.db, a.out, a.forta)
        print('%d mesaje exportate din %s in %s' % (n, a.db, a.out))
    else:
        st = status(a.db)
        print('asistent_fir lipseste din %s' % a.db if st is None else '%d mesaje, rev maxim %d (%s)' % (st[0], st[1], a.db))
    return 0


if __name__ == '__main__':
    sys.exit(main())
