"""Masura chatului lui Torq (decizia Knowledge `references/decizii/2026-12-05-torq-definitiv.md`, principiul 5).

Citeste baza in modul doar-citire si scoate, pe ultimele N zile:
- cate mesaje are fiecare loc pe zi (`chat`, `lucru`, `activitate`, `sistem`, `idei`);
- ce tipuri ajung in chat;
- mediana si p90 ale lungimii textului lui Torq in chat, fata de mesajele lui Ion.

Tinta din decizie: mediana textului lui Torq in chat <= 140 de caractere (2026-12-05: 261, p90 833).

    python scripts/masura_chat.py                # ultimele 7 zile, baza din PIF_DB_PATH sau pif_dashboard.db
    python scripts/masura_chat.py --zile 30 --db cale/pif_dashboard.db
"""
import argparse
import collections
import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

LOCURI = ('chat', 'lucru', 'activitate', 'sistem', 'idei', 'stiri')
TINTA_MEDIANA = 140


def cuantila(valori, q):
    """Cuantila `q` (0..1) dupa rang, pe o lista sortata; None pentru lista goala."""
    if not valori:
        return None
    return valori[min(len(valori) - 1, int(len(valori) * q))]


def masoara(conn, zile, acum=None):
    """-> dict cu numaratorile si lungimile din ultimele `zile` zile."""
    prag = ((acum or datetime.now(timezone.utc)) - timedelta(days=zile)).strftime('%Y-%m-%dT%H:%M:%SZ')
    randuri = conn.execute('SELECT ts, cine, tip, loc, rand FROM asistent_fir WHERE ts >= ? ORDER BY pos', (prag,)).fetchall()
    pe_zi = collections.defaultdict(collections.Counter)
    tipuri_chat = collections.Counter()
    torq, ion = [], []
    for ts, cine, tip, loc, rand in randuri:
        pe_zi[ts[:10]][loc] += 1
        if loc != 'chat':
            continue
        text = (json.loads(rand or '{}').get('text') or '')
        if cine == 'ion':
            ion.append(len(text))
        else:
            tipuri_chat[tip] += 1
            torq.append(len(text))
    torq.sort()
    ion.sort()
    return {'de_la': prag, 'mesaje': len(randuri), 'pe_zi': {z: dict(c) for z, c in sorted(pe_zi.items())},
            'tipuri_chat': dict(tipuri_chat.most_common()),
            'torq': {'n': len(torq), 'mediana': cuantila(torq, 0.5), 'p90': cuantila(torq, 0.9)},
            'ion': {'n': len(ion), 'mediana': cuantila(ion, 0.5)}}


def main(argv=None):
    ap = argparse.ArgumentParser(description='Masura chatului lui Torq: locuri pe zi, tipuri in chat, lungimea textelor.')
    ap.add_argument('--zile', type=int, default=7)
    ap.add_argument('--db', default=os.environ.get('PIF_DB_PATH', 'pif_dashboard.db'))
    ap.add_argument('--json', action='store_true', help='rezultatul ca JSON')
    a = ap.parse_args(argv)
    if not os.path.exists(a.db):
        print(f'Nu gasesc baza {a.db}: da calea cu --db sau PIF_DB_PATH.', file=sys.stderr)
        return 2
    conn = sqlite3.connect(f'file:{a.db}?mode=ro', uri=True)
    try:
        r = masoara(conn, a.zile)
    finally:
        conn.close()
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return 0
    print(f'{r["mesaje"]} mesaje de la {r["de_la"]}')
    print('zi          ' + ' '.join(f'{l:>10}' for l in LOCURI))
    for zi, c in r['pe_zi'].items():
        print(f'{zi}  ' + ' '.join(f'{c.get(l, 0):>10}' for l in LOCURI))
    print('in chat, de la Torq: ' + ', '.join(f'{t} {n}' for t, n in r['tipuri_chat'].items()))
    t, i = r['torq'], r['ion']
    print(f'lungimea textului lui Torq in chat: mediana {t["mediana"]}, p90 {t["p90"]} (n={t["n"]}); tinta mediana <= {TINTA_MEDIANA}')
    print(f'lungimea mesajelor lui Ion: mediana {i["mediana"]} (n={i["n"]})')
    return 0


if __name__ == '__main__':
    sys.exit(main())
