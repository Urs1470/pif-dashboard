# Clasa unui rand din firul asistentului, pentru pagina Work din Torqa (decizia lui Ion din 2026-12-09, etapa 1).
# Work tine doar deciziile adevarate (putine, puse ca intrebare, unde numai Ion stie sau vrea) si aprobarile pentru ce nu se mai poate desface
# sau pleaca la altii; restul e un jurnal pe care Torq il inchide singur. Fiecare mesaj `alerta`, `info` sau `rezultat` din `GET /api/asistent`
# primeste de la server `clasa`, `cheie` si `repetari`; fiecare item din `registru.items[]` primeste `clasa`.
#
#   clasa     decizie | aprobare | mana | jurnal
#             decizie  = Ion hotaraste (cand, daca, cum); aprobare = ceva ireversibil sau care pleaca la altii;
#             mana     = doar Ion poate face pasul (autentificare, bani, o repornire data de mana); jurnal = Torq il inchide singur.
#   cheie     cheia stabila a problemei (`unitate:<unitate>`, `limita:<masina>`, `item:<id>`, `noapte:<titlu>`), sau null: doua mesaje cu
#             aceeasi cheie sunt aceeasi problema
#   repetari  cate mesaje cu aceeasi cheie sunt in firul primit, in cele 7 zile pana la `ts`-ul mesajului (inclusiv el); null fara cheie
#   escaladat true doar cand regula de mai jos a ridicat mesajul la `decizie`
#
# Escaladarea: o problema de baza `jurnal` care apare a doua oara in 7 zile nu mai e jurnal, dar Ion e intrebat o singura data, nu de N ori:
# cel mai nou mesaj al cheii devine `decizie` (`escaladat: true`), cele mai vechi raman `jurnal`. Doua picari la 8 zile una de alta nu se
# escaladeaza (fiecare vede o singura aparitie in fereastra ei). Cheile din `CHEI_FARA_ESCALADARE` (anunturi si mementouri, nu caderi) nu se
# escaladeaza niciodata; `repetari` li se numara la fel.
#
# Tabelul claselor de baza sta aici, o singura data (`clasa_de_baza`, `_dupa_item`). Un mesaj care poarta deja `clasa` si/sau `cheie` valide in
# documentul stocat (le pune `POST /api/asistent/fir`) le pastreaza pe acelea, nu pe ale tabelului. Orice `alerta` pe care tabelul n-o
# cunoaste e `decizie`: ce nu se stie ramane in fata lui Ion.
#
# Modulul nu importa nimic din proiect (functii pure, ca `asistent_loc.py`): il folosesc ruta GET si testele. Costul: o trecere peste mesaje,
# plus cate o cautare binara pe cheie pentru `repetari` (firul din vedere are cel mult 100 de mesaje).

import bisect
import re
import unicodedata
from datetime import datetime, timedelta, timezone

CLASE = ('decizie', 'aprobare', 'mana', 'jurnal')
TIPURI = ('alerta', 'info', 'rezultat')            # singurele tipuri care primesc clasa; chatul si restul nu primesc nimic
MAX_CHEIE = 120
FEREASTRA = timedelta(days=7)

TITLU_UNITATE = 'serviciu picat pe server'         # titlul pus de `alerta-unitate.py` din Knowledge (comparat fara diacritice si litere mari)
TITLU_AUTENTIFICARE = 'autentificare claude pe server'
TITLU_CERERI = 'cereri noi'
TITLU_CADERE_NET = 'caderea internetului pe server'  # titlul pus de `sonda-net.py` din Knowledge dupa revenire: caderea s-a incheiat deja
TITLURI_NOAPTE = ('munca de noapte', 'raportul de noapte')   # prefixe: „Munca de noapte e in pauza|s-a oprit|a cazut”; raportul e alerta doar cand bucla e in pauza

_RE_UNITATE = re.compile(r'„([^”]+)”')
_RE_UNITATE_TEXT = re.compile(r'serviciul „[^”]+” de pe server a picat')
_RE_LIMITA = re.compile(r'^pe ([^,]+), limita [^.]*?a contului max')    # „Pe IONPC, limita saptamanala a contului Max e 82% ...” (coada.py)
_RE_LOGIN = re.compile(r'claude.{0,80}(login|delogat|autentific)|(login|delogat|autentific).{0,80}claude', re.DOTALL)


def _norm(v):
    """Text fara diacritice, cu litere mici ('' cand nu e text): regulile compara cuvinte, nu ortografie."""
    if not isinstance(v, str):
        return ''
    return ''.join(c for c in unicodedata.normalize('NFKD', v) if not unicodedata.combining(c)).casefold()


def _slug(v):
    return re.sub(r'[^a-z0-9]+', '-', v).strip('-')


def _moment(v):
    """`ts` ISO ca moment cu fus (fara fus = UTC), sau None."""
    if not isinstance(v, str):
        return None
    try:
        d = datetime.fromisoformat(v[:-1] + '+00:00' if v.endswith('Z') else v)
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _cheie_valida(v):
    return isinstance(v, str) and 1 <= len(v) <= MAX_CHEIE and bool(v.strip())


def _dupa_item(item_id, text):
    """Clasa dupa id-ul itemului din registru si textul lui (`de_ce`), sau None cand tabelul n-are o regula (atunci decide tipul).
    `text` e deja normalizat (`_norm`)."""
    if item_id.startswith('torqa:'):
        if 'restant' in text:
            return 'decizie'              # Ion trebuie sa spuna cand
        if 'termen azi' in text:
            return 'jurnal'               # taskul e deja in Today
        return None
    if item_id.startswith('finante:'):
        return 'mana'
    if item_id.startswith('vault:inbox'):
        return 'jurnal'
    if item_id.startswith('claude:'):
        return 'decizie' if 'cere ion' in text else 'jurnal'
    if item_id.startswith('sistem:'):
        if item_id.startswith('sistem:santinela:obsidian-pc'):
            return 'aprobare'
        if item_id.startswith('sistem:stare:login') or _RE_LOGIN.search(text):
            return 'mana'
        return 'jurnal'
    return None


def _implicit(tip):
    """Ce se intampla cand nicio regula nu se potriveste: orice alerta necunoscuta e decizie, restul e jurnal."""
    return 'decizie' if tip == 'alerta' else 'jurnal'


def clasa_de_baza(r):
    """(clasa, cheie) dupa tabel, pentru un mesaj `r` (dict cu `tip`, `titlu`, `text`, `item_id`) al asistentului, sau None cand `tip` nu e
    alerta|info|rezultat. `clasa`/`cheie` valide din document bat tabelul (fiecare separat). Fara escaladare: asta e clasa unui mesaj singur.
    Regulile, in ordine (prima care se potriveste hotaraste clasa si cheia):
      1. alerta „Serviciu picat pe server” (titlul, sau textul „Serviciul „<unitate>” de pe server a picat”) -> jurnal, `unitate:<unitate>`
      2. „Pe <masina>, limita ... a contului Max ...” (coada) -> jurnal, `limita:<masina>`
      2b. „Căderea internetului pe server” (sonda-net, trimisă după revenire) -> jurnal, `net:server`
      3. mesaj cu `item_id` -> `_dupa_item`, `item:<item_id>`
      4. titlurile din evolve_night: „Autentificare Claude pe server” -> mana; „... Trebuie data de mana.” in text -> mana;
         „Cereri noi” (doar alerta) -> aprobare; „Munca de noapte ...” / „Raportul de noapte” -> jurnal; toate cu `noapte:<titlu>`
      5. un text despre loginul Claude -> mana
      6. fara regula: `info` si `rezultat` -> jurnal, `alerta` -> decizie
    Un `info` e mereu jurnal (nu suna, nu cere nimic), oricare regula l-ar fi potrivit."""
    tip = r.get('tip')
    if tip not in TIPURI:
        return None
    titlu, text = _norm(r.get('titlu')), _norm(r.get('text'))
    item_id = r.get('item_id') if isinstance(r.get('item_id'), str) and r.get('item_id') else None
    clasa = cheie = None
    m_limita = _RE_LIMITA.match(text)
    if titlu == TITLU_UNITATE or _RE_UNITATE_TEXT.search(text):
        unitate = _RE_UNITATE.search(r.get('text') if isinstance(r.get('text'), str) else '')
        clasa, cheie = 'jurnal', ('unitate:' + unitate.group(1).strip() if unitate else None)
    elif m_limita:
        clasa, cheie = 'jurnal', 'limita:' + _slug(m_limita.group(1))
    elif titlu == TITLU_CADERE_NET:
        # Ion, 2026-12-16 (planșa 12 din Work): o cădere încheiată nu întreabă nimic; a doua în 7 zile devine o singură întrebare
        clasa, cheie = 'jurnal', 'net:server'
    elif item_id:
        clasa, cheie = _dupa_item(item_id, text) or _implicit(tip), 'item:' + item_id
    else:
        if titlu == TITLU_AUTENTIFICARE or 'trebuie data de mana' in text:
            clasa, de_noapte = 'mana', True
        elif titlu == TITLU_CERERI:
            clasa, de_noapte = ('aprobare' if tip == 'alerta' else 'jurnal'), True
        elif titlu.startswith(TITLURI_NOAPTE):
            clasa, de_noapte = 'jurnal', True
        elif _RE_LOGIN.search(text):
            clasa, de_noapte = 'mana', False
        else:
            clasa, de_noapte = _implicit(tip), False
        if de_noapte and r.get('titlu'):
            cheie = 'noapte:' + r['titlu'].strip()
    if tip == 'info':
        clasa = 'jurnal'
    if _cheie_valida(r.get('cheie')):
        cheie = r['cheie']
    if r.get('clasa') in CLASE:
        clasa = r['clasa']
    return clasa, (cheie[:MAX_CHEIE] if cheie else None)


def clasa_item(it):
    """Clasa unui item din registru (`registru.items[]`), cu aceleasi reguli ca la mesaje, dupa `id` si `de_ce`; un item `claude` e un
    rezultat, orice alt item o alerta (ca in `atentie.corp_item`)."""
    if not isinstance(it, dict) or not isinstance(it.get('id'), str):
        return _implicit('alerta')
    return _dupa_item(it['id'], _norm(it.get('de_ce'))) or _implicit('rezultat' if it.get('sursa') == 'claude' else 'alerta')


# Ce nu se escaladeaza, fiindca repetarea nu e o problema care pica a doua oara: limita contului Max e un anunt, un task Torqa se
# reposteaza cand ii trece termenul (iar „restant” e deja decizie), o nota din inbox cand ii creste varsta, raportul de noapte vine
# in fiecare noapte (o nereusita din el e in registru, cu cheia ei).
CHEI_FARA_ESCALADARE = ('limita:', 'item:torqa:', 'item:vault:', 'noapte:')


def clasifica(mesaje):
    """{id: {clasa, cheie, repetari[, escaladat]}} pentru mesajele `alerta|info|rezultat` din lista `mesaje` (dict-uri, in ordinea firului);
    celelalte nu apar. `repetari` si escaladarea se socotesc doar pe lista primita: pentru o vedere partiala (delta) apelantul da fereastra
    intreaga si ia din rezultat ce are nevoie."""
    elemente = []                                   # (id, clasa, cheie, moment)
    momente = {}                                    # cheie -> momentele mesajelor ei (sortate mai jos)
    ultimul = {}                                    # cheie -> pozitia (in `elemente`) a celui mai nou mesaj
    for r in mesaje:
        if not isinstance(r, dict) or not isinstance(r.get('id'), str):
            continue
        baza = clasa_de_baza(r)
        if baza is None:
            continue
        clasa, cheie = baza
        moment = _moment(r.get('ts'))
        if cheie is not None:
            ultimul[cheie] = len(elemente)
            if moment is not None:
                momente.setdefault(cheie, []).append(moment)
        elemente.append((r['id'], clasa, cheie, moment))
    for lista in momente.values():
        lista.sort()
    iesire = {}
    for ix, (id_, clasa, cheie, moment) in enumerate(elemente):
        if cheie is None:
            iesire[id_] = {'clasa': clasa, 'cheie': None, 'repetari': None}
            continue
        if moment is None:
            repetari = 1
        else:
            lista = momente[cheie]
            repetari = bisect.bisect_right(lista, moment) - bisect.bisect_left(lista, moment - FEREASTRA)
        iesire[id_] = {'clasa': clasa, 'cheie': cheie, 'repetari': repetari}
        if clasa == 'jurnal' and repetari >= 2 and ultimul[cheie] == ix and not cheie.startswith(CHEI_FARA_ESCALADARE):
            iesire[id_].update(clasa='decizie', escaladat=True)
    return iesire
