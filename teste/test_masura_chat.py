"""scripts/masura_chat.py: numaratorile pe loc si lungimile din chat (decizia Knowledge 2026-12-05-torq-definitiv, principiul 5)."""
import json
import sqlite3
import unittest
from datetime import datetime, timezone

from _baza import RADACINA  # radacina si scripts/ in sys.path

import masura_chat

assert RADACINA


class TestMasuraChat(unittest.TestCase):
    def baza(self, randuri):
        conn = sqlite3.connect(':memory:')
        conn.execute('CREATE TABLE asistent_fir (pos INTEGER PRIMARY KEY, ts TEXT, cine TEXT, tip TEXT, loc TEXT, rand TEXT)')
        for ts, cine, tip, loc, text in randuri:
            conn.execute('INSERT INTO asistent_fir (ts, cine, tip, loc, rand) VALUES (?, ?, ?, ?, ?)',
                         (ts, cine, tip, loc, json.dumps({'text': text})))
        return conn

    def test_numara_locurile_si_masoara_doar_chatul(self):
        conn = self.baza([
            ('2026-12-05T08:00:00Z', 'ion', 'mesaj', 'chat', 'Salut'),
            ('2026-12-05T08:00:05Z', 'asistent', 'raspuns', 'chat', 'x' * 100),
            ('2026-12-05T08:01:00Z', 'asistent', 'rezultat', 'chat', 'y' * 300),
            ('2026-12-05T08:02:00Z', 'asistent', 'lucreaza', 'lucru', 'z' * 900),
            ('2026-11-01T08:00:00Z', 'asistent', 'raspuns', 'chat', 'vechi' * 100),
        ])
        r = masura_chat.masoara(conn, 7, acum=datetime(2026, 12, 6, tzinfo=timezone.utc))
        self.assertEqual(r['mesaje'], 4, 'mesajul de acum o luna nu intra')
        self.assertEqual(r['pe_zi'], {'2026-12-05': {'chat': 3, 'lucru': 1}})
        self.assertEqual(r['tipuri_chat'], {'raspuns': 1, 'rezultat': 1})
        self.assertEqual(r['torq'], {'n': 2, 'mediana': 300, 'p90': 300})
        self.assertEqual(r['ion'], {'n': 1, 'mediana': 5})

    def test_baza_goala(self):
        r = masura_chat.masoara(self.baza([]), 7)
        self.assertEqual((r['mesaje'], r['torq']['mediana'], r['ion']['mediana']), (0, None, None))


if __name__ == '__main__':
    unittest.main()
