# Nota de teren: o linie adaugata sub antetul zilei in `notes.md` al unui proiect (`POST /api/vault/nota-teren`, ruta e in `blueprints/vault.py`).
# Functii pure, fara rute si fara imprumuturi din proiect.
#
# `insereaza` e portul fidel al lui `pifVaultFieldNoteInsert` din Torqa (`pif-vault-knowledge-docs.util.ts`): acelasi text la octet, pe aceleasi cazuri
# (`teste/test_vault_nota_teren.py` repeta cazurile din spec-ul lui). Diferentele de limbaj sunt tratate pe rand:
#   - `\s` si `trim()` din JS iau setul de spatii al lui ECMAScript (cu U+00A0, U+FEFF, U+2028...), nu pe cel al lui Python: `_SPATII` il scrie explicit;
#   - `$` din JS (fara steag `m`) e doar sfarsitul textului, iar `.` nu prinde `\n`, `\r`, U+2028, U+2029: aici `fullmatch` si o clasa explicita;
#   - lungimea in JS e in unitati UTF-16; aici e in caractere (puncte de cod), deci un emoji cu doua unitati conteaza o data.
# Singura abatere voita: un `\r` ramas singur in text (nu `\r\n`) devine spatiu, ca sa nu intre in fisier un capat de linie neasteptat.

import re

LUNGIME_MAX_TEXT = 4000

_SPATII = '\t\n\v\f\r                  　﻿'
_RE_ZI = re.compile(r'([0-9]{2})\.([0-9]{2})\.([0-9]{4})')
_RE_ORA = re.compile(r'([01][0-9]|2[0-3]):([0-5][0-9])')
_RE_CALE = re.compile(r'wiki/job/projects/([^/]+)/([^/]+)/notes\.md')
_RE_SFARSIT_LINIE = re.compile(r'\r?\n+')
_RE_SECTIUNE = re.compile(r' {0,3}#{1,3}[ \t]')
_RE_GARD = re.compile(r' {0,3}(?:`{3,}|~{3,})')
_RE_LINII = re.compile(r'\r?\n')
_FARA_LINIE = '\n\r  '                       # ce nu prinde `.` in JS


def taie(text):
    """`String.prototype.trim` din JS."""
    return text.strip(_SPATII)


def cale_nota_teren(cale):
    """(client, slug) daca `cale` e exact `wiki/job/projects/<client>/<slug>/notes.md`, altfel None. Clientul si slug-ul: o componenta fara `/`."""
    m = _RE_CALE.fullmatch(cale) if isinstance(cale, str) else None
    return m.groups() if m else None


def zi_valida(zi):
    """`DD.MM.YYYY` cu cifre ASCII si o zi care exista in calendar (anul 1900-2999)."""
    import datetime
    m = _RE_ZI.fullmatch(zi) if isinstance(zi, str) else None
    if not m:
        return False
    z, l, a = (int(x) for x in m.groups())
    if not 1900 <= a <= 2999:
        return False
    try:
        datetime.date(a, l, z)
    except ValueError:
        return False
    return True


def ora_valida(ora):
    """`HH:MM`, 00:00-23:59, cifre ASCII."""
    return isinstance(ora, str) and _RE_ORA.fullmatch(ora) is not None


def _linii_text(linii):
    """Care linii nu sunt intr-un gard de cod (liniile gardului conteaza ca „in interior”)."""
    in_gard = False
    iesire = []
    for linie in linii:
        if _RE_GARD.match(linie):
            in_gard = not in_gard
            iesire.append(False)
        else:
            iesire.append(not in_gard)
    return iesire


def _antet_zi(zi):
    """Antetul unei zile, in cele doua forme ale notelor: `## [11.12.2026]` / `## 11.12.2026` si `## 2026-12-11 — dosar` / `## [2026-12-11]`; text dupa data e permis."""
    d, l, a = zi.split('.')
    forme = '|'.join(re.escape(f) for f in (zi, '%s-%s-%s' % (a, l, d)))
    return re.compile(r' {0,3}##[ \t]+\[?(?:%s)\]?(?:[ \t][^%s]*)?' % (forme, re.escape(_FARA_LINIE)))


def linie_nota(ora, text):
    """Linia scrisa: `**HH:MM** text`, textul pe un singur rand (`\\r?\\n+` -> un spatiu)."""
    text = _RE_SFARSIT_LINIE.sub(' ', taie(text)).replace('\r', ' ')
    return '**%s** %s' % (ora, text)


def _fara_newline_final(text):
    """Taie sirul final de `\\r?\\n` (echivalentul lui `.replace(/(?:\\r?\\n)*$/, '')`)."""
    sfarsit = len(text)
    while sfarsit and text[sfarsit - 1] == '\n':
        sfarsit -= 2 if sfarsit >= 2 and text[sfarsit - 2] == '\r' else 1
    return text[:sfarsit]


def exista(continut, zi, ora, text):
    """True daca linia exacta `**HH:MM** text` (cu textul adus pe un rand ca la `insereaza`) e deja in sectiunea zilei: dupa primul antet al zilei si pana la
    primul antet de nivel 1-3, in afara gardurilor de cod. Pe asta se bazeaza retrimiterea dupa un raspuns pierdut: aceeasi nota, aceeasi zi si acelasi minut nu se
    scrie a doua oara. Singura abatere de la `pifVaultFieldNoteInsert` din Torqa, care adauga mereu."""
    linii = _RE_LINII.split(continut)
    e_text = _linii_text(linii)
    antet = _antet_zi(zi)
    la = next((i for i, l in enumerate(linii) if e_text[i] and antet.fullmatch(l)), -1)
    if la < 0:
        return False
    intrare = linie_nota(ora, text)
    for i in range(la + 1, len(linii)):
        if e_text[i] and _RE_SECTIUNE.match(linii[i]):
            break
        if e_text[i] and linii[i] == intrare:
            return True
    return False


def insereaza(continut, zi, ora, text):
    """Textul notei cu nota de teren scrisa sub antetul zilei: dupa ce e deja direct sub antet si inainte de primul sub-antet, ziua urmatoare sau un titlu nou
    (nivel 1-3), ca sa apartina zilei si nu ultimei sub-sectiuni de deasupra. Liniile dintr-un gard de cod nu sunt antete. O zi fara antet primeste unul, la
    sfarsitul notei. Sfarsitul de linie al notei (`\\r\\n` daca apare undeva, altfel `\\n`) se pastreaza; fisierul se termina cu unul singur."""
    eol = '\r\n' if '\r\n' in continut else '\n'
    linii = _RE_LINII.split(continut)
    e_text = _linii_text(linii)
    intrare = linie_nota(ora, text)
    antet = _antet_zi(zi)
    la = next((i for i, l in enumerate(linii) if e_text[i] and antet.fullmatch(l)), -1)
    if la < 0:
        corp = continut.rstrip(_SPATII)
        return '%s%s%s## [%s]%s%s%s%s' % (corp, eol, eol, zi, eol, eol, intrare, eol)
    sfarsit = la + 1
    while sfarsit < len(linii) and not (e_text[sfarsit] and _RE_SECTIUNE.match(linii[sfarsit])):
        sfarsit += 1
    ultima = sfarsit - 1
    while ultima > la and taie(linii[ultima]) == '':
        ultima -= 1
    inainte = linii[:ultima + 1]
    urmatoarea = ultima + 1
    while urmatoarea < len(linii) and taie(linii[urmatoarea]) == '':
        urmatoarea += 1
    dupa = linii[urmatoarea:]
    # o linie goala intre intrare si sub-antetul sau ziua care urmeaza; fisierul se termina cu un newline
    iesire = [*inainte, '', intrare, *(['', *dupa] if dupa else [])]
    return _fara_newline_final(eol.join(iesire)) + eol
