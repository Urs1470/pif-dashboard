# Rezumatul unui articol din News: raspunsul lui Torq ajunge in `stiri_articole.rezumat` (decizia docs/decizii/2026-12-10-reader-articole.md).
# Ruta `POST /api/stiri/articole/<id>/rezuma` (blueprints/stiri_articole.py) scrie cererea in firul asistentului si pune id-ul mesajului in
# `stiri_articole.rezumat_mesaj`; cand asistentul raspunde acelui mesaj (`raspuns_la`), `blueprints/asistent.py` cheama `copiaza` in ACEEASI
# tranzactie de scriere a firului, deci raspunsul si rezumatul apar impreuna sau deloc.
#
# Modulul nu importa nimic din proiect (asistent.py il importa, iar stiri_articole.py importa asistent.py: altfel ar fi un ciclu).

import logging
import re
import sqlite3

logger = logging.getLogger('pif_dashboard')

REZUMAT_MAX = 2000                       # `stiri_articole.rezumat`; textul unui mesaj al asistentului are cel mult 2000 de caractere
TIP_RASPUNS = 'raspuns'                  # doar raspunsul conversational al asistentului; liniile de progres (`lucreaza`), intrebarile si `info` nu sunt rezumate
RE_SUGESTII = re.compile(r'(?:\r?\n)*[ \t]*SUGESTII:[^\n]*\s*\Z', re.IGNORECASE)


def curata(text):
    """Textul raspunsului fara linia finala `SUGESTII: ...` (conducatorul o poate lasa in text) si fara spatii la capete."""
    return RE_SUGESTII.sub('', text or '').strip()


def copiaza(conn, mesaj_id, text, ts):
    """Raspunsul `mesaj_id`-ului cerut: daca un articol asteapta rezumatul (`rezumat_mesaj` = `mesaj_id`, `rezumat` inca gol), `text` (curatat) intra in
    `rezumat` si `ts` in `rezumat_la`. Primul raspuns castiga; un text gol dupa curatare nu se copiaza. Intoarce numarul de articole atinse (0 sau 1).
    Scrie pe conexiunea tranzactiei firului (o inchide apelantul); fara tabela (o baza fara v52) nu se intampla nimic."""
    if not isinstance(mesaj_id, str) or not mesaj_id:
        return 0
    rezumat = curata(text)[:REZUMAT_MAX]
    if not rezumat:
        return 0
    try:
        cursor = conn.execute('UPDATE stiri_articole SET rezumat = ?, rezumat_la = ? WHERE rezumat_mesaj = ? AND rezumat IS NULL',
                              (rezumat, ts, mesaj_id))
    except sqlite3.OperationalError as e:                  # tabela lipseste: un raspuns al asistentului nu trebuie sa cada din cauza asta
        logger.warning('Stiri: rezumatul mesajului %s nu s-a putut copia: %s', mesaj_id, e)
        return 0
    return cursor.rowcount
