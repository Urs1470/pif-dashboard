# Materiale Blueprint
# Centralizatorul de materiale al proiectelor deschise: ce e comandat (CT-uri, cu termenele
# confirmate din BC), ce e inca necomandat, listele de materiale (LM) din E100, firul de mailuri
# si alertele. Datele le aduna colectorul de pe PC-ul de job (Knowledge `tools/`, L-V la 08:00 si 13:00)
# si le urca la `PUT /api/materiale`; Torqa le citeste la `GET /api/materiale`. Alertele si taskurile lor
# le calculeaza serverul la PUT cand colectorul trimite `sursa.alerte = "server"` (blueprints/materiale_alerte.py).
#
# DE CE UN FISIER SI NU O TABELA (tiparul `blueprints/outlook.py`, decizia 2026-10-19): fiecare
# rulare trimite snapshot-ul complet, care se reface singur a doua zi; fara schema, fara migrare,
# fara backup. Pe disc stau doua fisiere, scrise atomic:
#   uploads/materiale/snapshot.json       ultima colectare
#   uploads/materiale/snapshot.prev.json  ultima colectare dintr-o zi ANTERIOARA
# Rotatia se face doar cand snapshot-ul nou e din alta zi decat cel curent: o rulare repetata in
# aceeasi zi il inlocuieste doar pe cel curent, deci marcajele raman „fata de ultima zi colectata".
#
# Marcajele (nou, mutat, cantitate, stare, disparut) le calculeaza serverul la citire, ca Torqa doar
# sa le afiseze. Decizia: docs/decizii/2026-11-06-materiale.md.
#
# Bifele manuale (2026-11-25): Ion bifeaza in Torqa ca un articol „a ajuns la destinatie" sau e „livrat", peste
# ce spune colectorul (`PUT /api/materiale/bifa`). Ele NU stau in snapshot (care se inlocuieste la fiecare colectare),
# ci in `app_settings`, cheia `materiale_bife` ({proiect_id: {cod_bc: {stare, la, colector: {stare, termen}}}}), ca
# sa intre in backup si sa supravietuiasca colectarii urmatoare. `GET /api/materiale` le aplica pe randurile din
# `proiecte[].materiale` (`stare`, `stare_colector`, `intarziat`, `rezumat`); alertele de livrare calculate la PUT le
# respecta (blueprints/materiale_alerte.py), iar la GET se aliniaza din nou cu bifele de acum (`realinia_alerte_start`,
# decizia 2026-11-26). `colector` e memoria bifei: starea si termenul pe care le trimitea
# colectorul cand Ion a bifat; nu iese niciodata in raspuns. O colectare care schimba starea sau termenul articolului
# (alta comanda pe acelasi cod) fara sa ajunga la starea bifei o expira: bifa se sterge, ca sa nu ascunda comanda
# noua (`mentine_bife`). Aceeasi colectare scoate bifele articolelor si proiectelor iesite din snapshot.
# Decizia: docs/decizii/2026-11-25-materiale-bifa.md.
#
# Alertele luate in seama (2026-12-14): Ion bifeaza in Torqa o alerta ca vazuta (`PUT /api/materiale/alerta`), ca sa
# iasa din lista. Marcajele stau tot in `app_settings`, cheia `materiale_alerte_vazute` ({proiect_id: {"tip|ref":
# {la, semn}}}); `GET /api/materiale` pune `vazuta: {la}` pe alerta cat ea spune acelasi lucru (`semn_alerta`: la
# alertele de livrare lista de materiale cu termenele, la celelalte nimic, cheia `tip|ref` ajunge). O alerta al carei
# continut s-a schimbat reapare; una disparuta din colectare isi pierde marcajul (`mentine_vazute`), deci daca
# problema revine e alerta noua. Taskul alertei nu se atinge. Decizia: docs/decizii/2026-12-14-alerte-vazute.md.
#
# Incercarea esuata (2026-12-09): cand PC-ul de job n-are retea (in deplasare, fara VPN) sau colectarea pica, colectorul
# raporteaza asta la `PUT /api/materiale/incercare` ({la, rezultat, mesaj}); se scrie ca `incercare.json`, langa
# snapshot, cu acelasi scriitor atomic. `GET /api/materiale` o arata (`incercare`) doar cat e mai noua decat `generat`:
# o colectare reusita o ascunde singura, fara cod in plus la PUT.
#
# Colectorul inca evolueaza (LM-urile din E100 abia urmeaza), deci validarea e toleranta: campurile
# din contract au tipul verificat, cele in plus se pastreaza cum vin.

import json
import logging
import os
import re
import secrets
import sqlite3
import time
from datetime import datetime, timedelta, timezone

from flask import Blueprint, jsonify, request

from blueprints import materiale_alerte
from blueprints.outlook import _data, _data_ora
from database import get_db
from utils import login_required, get_app_setting, UPLOAD_FOLDER

logger = logging.getLogger('pif_dashboard')

materiale_bp = Blueprint('materiale', __name__)

DIR_MATERIALE = os.path.join(UPLOAD_FOLDER, 'materiale')
CURENT = 'snapshot.json'
ANTERIOR = 'snapshot.prev.json'

MAX_CORP = 2 * 1024 * 1024
MAX_PROIECTE = 200
MAX_RANDURI = 5000          # pe lista, pe proiect
MAX_TEXT = 1000
MAX_ZILE_PONTAJ = 3000      # randuri in `pontaj_mele.zile`

# Termene care in BC nu sunt date reale (Ion, 2026-11-06: „pune data bruta si cu atentionare ca
# este neregula"). Data ramane cum vine; randul primeste `termen_neregulat: true`.
TERMENE_NEREGULATE = frozenset(('1900-01-01', '2030-12-31'))

# O colectare e „veche" cand a trecut mai mult de o zi lucratoare (L-V, fara sarbatori) de la ea,
# plus o marja pentru o rulare intarziata (PC pornit mai tarziu, Outlook lent).
MARJA_VECHI = timedelta(hours=2)

# Bifele manuale: cheia din `app_settings`, nivelul fiecarei stari fata de colector (livrat > la_destinatie > restul)
# si starile colectorului care inca asteapta o livrare (`$InCurs` din tools/materiale-colector.ps1).
CHEIE_BIFE = 'materiale_bife'
NIVEL_BIFA = materiale_alerte.NIVEL_BIFA
STARI_IN_CURS = ('in_tranzit', 'confirmat', 'comandat', 'din_stoc', 'necomandat')
MAX_CORP_BIFA = 16 * 1024
CHEIE_VAZUTE = 'materiale_alerte_vazute'
INCERCARE = 'incercare.json'
MAX_CORP_INCERCARE = 4 * 1024
MAX_MESAJ_INCERCARE = 300
REZULTATE_INCERCARE = ('fara-retea', 'eroare')

TIPURI_MAIL = ('comanda_mail', 'stare_lm', 'livrare', 'alt')
_RE_ID = re.compile(r'[A-Za-z0-9_-]{1,64}')
_RE_TIP = re.compile(r'[a-z_]{1,40}')
_RE_ENTRY_ID = re.compile(r'[0-9A-Fa-f]{20,1024}')
# Data unui mail: YYYY-MM-DDTHH:MM, cu secunde si offset optionale (ora locala de pe PC-ul de job).
_RE_DATA_MAIL = re.compile(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:\d{2})?')


class EroareCorp(ValueError):
    """Corpul nu respecta contractul; mesajul spune calea campului."""


# --------------------------------------------------------------------------- validarea

def _text(obj, camp, cale, obligatoriu=False):
    v = obj.get(camp)
    if v is None and not obligatoriu:
        return
    if not isinstance(v, str):
        raise EroareCorp('%s.%s: trebuie sa fie text' % (cale, camp))
    if len(v) > MAX_TEXT:
        raise EroareCorp('%s.%s: maximum %d de caractere' % (cale, camp, MAX_TEXT))
    if obligatoriu and not v.strip():
        raise EroareCorp('%s.%s: nu poate fi gol' % (cale, camp))


def _numar(obj, camp, cale, obligatoriu=False):
    v = obj.get(camp)
    if v is None and not obligatoriu:
        return
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise EroareCorp('%s.%s: trebuie sa fie numar' % (cale, camp))


def _intreg_sau_null(obj, camp, cale):
    v = obj.get(camp)
    if v is not None and (isinstance(v, bool) or not isinstance(v, int)):
        raise EroareCorp('%s.%s: trebuie sa fie numar intreg sau null' % (cale, camp))


def _data_sau_null(obj, camp, cale):
    v = obj.get(camp)
    if v is not None and _data(v) is None:
        raise EroareCorp('%s.%s: trebuie sa fie YYYY-MM-DD sau null' % (cale, camp))


def _lista(obj, camp, cale, maxim=MAX_RANDURI):
    """Lista din `camp`, sau [] cand lipseste (colectorul poate inca sa nu trimita o sectiune)."""
    v = obj.get(camp)
    if v is None:
        return []
    if not isinstance(v, list):
        raise EroareCorp('%s.%s: trebuie sa fie o lista' % (cale, camp))
    if len(v) > maxim:
        raise EroareCorp('%s.%s: maximum %d de elemente' % (cale, camp, maxim))
    for ix, el in enumerate(v):
        if not isinstance(el, dict):
            raise EroareCorp('%s.%s[%d]: trebuie sa fie obiect' % (cale, camp, ix))
    return v


def _lm(r, cale):
    if isinstance(r.get('nr'), bool) or not isinstance(r.get('nr'), int) or r['nr'] < 0:
        raise EroareCorp('%s.nr: numarul LM-ului, intreg >= 0' % cale)
    _text(r, 'stare', cale)
    _data_sau_null(r, 'data_stare', cale)
    _data_sau_null(r, 'creat', cale)


def _termen(r, cale):
    _text(r, 'ct', cale, obligatoriu=True)
    _text(r, 'cod_articol', cale, obligatoriu=True)
    _data_sau_null(r, 'termen_confirmat', cale)
    _numar(r, 'cantitate_restanta', cale, obligatoriu=True)
    _intreg_sau_null(r, 'lm', cale)
    for camp in ('cod_proiect_bc', 'descriere', 'um', 'furnizor', 'cod_furnizor', 'rezervat_din',
                 'locatie', 'rezervat_pentru', 'automatic_shipping'):
        _text(r, camp, cale)


def _necomandat(r, cale):
    _text(r, 'ct', cale, obligatoriu=True)
    _text(r, 'cod_articol', cale, obligatoriu=True)
    _numar(r, 'cantitate_necomandata', cale, obligatoriu=True)
    _data_sau_null(r, 'data_creare_ct', cale)
    _intreg_sau_null(r, 'lm', cale)
    for camp in ('cod_proiect_bc', 'descriere', 'um', 'furnizor_implicit', 'producator', 'achizitor',
                 'rezervat_din', 'rezervat_pentru', 'automatic_shipping'):
        _text(r, camp, cale)


def _mail(r, cale):
    v = r.get('data')
    if not isinstance(v, str) or not _RE_DATA_MAIL.fullmatch(v):
        raise EroareCorp('%s.data: YYYY-MM-DDTHH:MM (secunde si offset optionale)' % cale)
    _text(r, 'subiect', cale, obligatoriu=True)
    _text(r, 'de_la', cale)
    if r.get('tip') not in TIPURI_MAIL:
        raise EroareCorp('%s.tip: una din %s' % (cale, '|'.join(TIPURI_MAIL)))
    eid = r.get('entry_id')
    if eid not in (None, '') and (not isinstance(eid, str) or not _RE_ENTRY_ID.fullmatch(eid)):
        raise EroareCorp('%s.entry_id: EntryID-ul Outlook (20-1024 de caractere hex), gol sau null' % cale)
    ct = r.get('ct')
    if ct is not None and (not isinstance(ct, list) or not all(isinstance(x, str) for x in ct)):
        raise EroareCorp('%s.ct: lista de texte' % cale)
    _intreg_sau_null(r, 'lm', cale)


def _alerta(r, cale):
    if not isinstance(r.get('tip'), str) or not _RE_TIP.fullmatch(r['tip']):
        raise EroareCorp('%s.tip: 1-40 de caractere din a-z si _' % cale)
    _text(r, 'text', cale, obligatoriu=True)
    _data_sau_null(r, 'din', cale)
    _text(r, 'ref', cale)


SECTIUNI = (('lm', _lm), ('termene', _termen), ('necomandate', _necomandat),
            ('mailuri', _mail), ('alerte', _alerta))


def _pontaj_mele(corp):
    """`pontaj_mele` (optional, la nivelul snapshot-ului): zilele din pontajul lui Ion, pentru Torqa.
    Lipsa sau null -> None (nu se scrie in snapshot). Doar cele patru chei cunoscute trec mai departe.
    Nu se compara cu `proiecte` si nu intra in marcajele fata de ziua anterioara."""
    v = corp.get('pontaj_mele')
    if v is None:
        return None
    if not isinstance(v, dict):
        raise EroareCorp('pontaj_mele: trebuie sa fie obiect sau null')
    for camp in ('de_la', 'pana_la'):
        if _data(v.get(camp)) is None:
            raise EroareCorp('pontaj_mele.%s: trebuie sa fie YYYY-MM-DD' % camp)
    if v['de_la'] > v['pana_la']:
        raise EroareCorp('pontaj_mele.pana_la: nu poate fi inaintea lui de_la')
    if v.get('zile') is None:
        raise EroareCorp('pontaj_mele.zile: trebuie sa fie o lista')
    zile = []
    for ix, z in enumerate(_lista(v, 'zile', 'pontaj_mele', MAX_ZILE_PONTAJ)):
        cale = 'pontaj_mele.zile[%d]' % ix
        if _data(z.get('zi')) is None:
            raise EroareCorp('%s.zi: trebuie sa fie YYYY-MM-DD' % cale)
        for camp in ('cod', 'linie'):
            _text(z, camp, cale)
            if z.get(camp) is not None and not z[camp].strip():
                raise EroareCorp('%s.%s: nu poate fi gol (sau null)' % (cale, camp))
        _numar(z, 'ore', cale, obligatoriu=True)
        if not 0 <= z['ore'] <= 24:             # si NaN / Infinity, pe care json.loads le accepta, cad aici
            raise EroareCorp('%s.ore: intre 0 si 24' % cale)
        zile.append({'zi': z['zi'], 'cod': z.get('cod'), 'linie': z.get('linie'), 'ore': z['ore']})
    return {'de_la': v['de_la'], 'pana_la': v['pana_la'], 'zile': zile}


def _finalizate(corp):
    """`finalizate` (optional, la varf): proiectele cu PV emis pe care contabilitatea nu le-a inchis inca in BC.
    Colectorul trimite doar orele si costurile lor (fara materiale, deci fara alerte); se urmaresc pana la
    `Job.Status` = 3 in BC (Ion, 2026-12-14). Campurile in plus se pastreaza. None cand lipseste."""
    v = corp.get('finalizate')
    if v is None:
        return None
    if not isinstance(v, list):
        raise EroareCorp('finalizate: trebuie sa fie o lista')
    if len(v) > MAX_PROIECTE:
        raise EroareCorp('finalizate: maximum %d' % MAX_PROIECTE)
    iesire, vazute = [], set()
    for ix, p in enumerate(v):
        cale = 'finalizate[%d]' % ix
        if not isinstance(p, dict):
            raise EroareCorp('%s: trebuie sa fie obiect' % cale)
        pid = p.get('proiect_id')
        if not isinstance(pid, str) or not _RE_ID.fullmatch(pid):
            raise EroareCorp('%s.proiect_id: id-ul din /api/proiecte (1-64 de caractere A-Z a-z 0-9 _ -)' % cale)
        if pid in vazute:
            raise EroareCorp('%s.proiect_id: duplicat in snapshot' % cale)
        vazute.add(pid)
        _text(p, 'cod_proiect', cale, obligatoriu=True)
        q = dict(p)
        q['linii_pontaj'] = _lista(p, 'linii_pontaj', cale)
        iesire.append(q)
    return iesire


def valideaza_snapshot(corp):
    """Corpul JSON -> snapshot de scris (campurile in plus ale proiectelor se pastreaza, sectiunile
    lipsa devin []; la varf trec doar `generat`, `sursa`, `proiecte`, `pontaj_mele` si `finalizate`), sau EroareCorp
    cu calea campului. Nu scrie nimic."""
    if not isinstance(corp, dict):
        raise EroareCorp('corpul trebuie sa fie un obiect JSON')
    if _data_ora(corp.get('generat')) is None:
        raise EroareCorp('generat: data si ora ISO cu offset, ex. 2026-11-06T08:02:11+02:00')
    sursa = corp.get('sursa')
    if sursa is not None and (not isinstance(sursa, dict)
                              or not all(isinstance(v, str) and len(v) <= MAX_TEXT for v in sursa.values())):
        raise EroareCorp('sursa: obiect cu valori text')
    proiecte = corp.get('proiecte')
    if not isinstance(proiecte, list):
        raise EroareCorp('proiecte: trebuie sa fie o lista')
    if len(proiecte) > MAX_PROIECTE:
        raise EroareCorp('proiecte: maximum %d' % MAX_PROIECTE)
    vazute = set()
    iesire = []
    for ix, p in enumerate(proiecte):
        cale = 'proiecte[%d]' % ix
        if not isinstance(p, dict):
            raise EroareCorp('%s: trebuie sa fie obiect' % cale)
        pid = p.get('proiect_id')
        if not isinstance(pid, str) or not _RE_ID.fullmatch(pid):
            raise EroareCorp('%s.proiect_id: id-ul din /api/proiecte (1-64 de caractere A-Z a-z 0-9 _ -)' % cale)
        if pid in vazute:
            raise EroareCorp('%s.proiect_id: duplicat in snapshot' % cale)
        vazute.add(pid)
        _text(p, 'cod_proiect', cale, obligatoriu=True)
        proiect = dict(p)
        for sectiune, valideaza in SECTIUNI:
            randuri = _lista(p, sectiune, cale)
            for jx, r in enumerate(randuri):
                valideaza(r, '%s.%s[%d]' % (cale, sectiune, jx))
            proiect[sectiune] = randuri
        iesire.append(proiect)
    rezultat = {'generat': corp['generat'], 'sursa': sursa or {}, 'proiecte': iesire}
    pontaj = _pontaj_mele(corp)
    if pontaj is not None:
        rezultat['pontaj_mele'] = pontaj
    finalizate = _finalizate(corp)
    if finalizate is not None:
        rezultat['finalizate'] = finalizate
    return rezultat


# --------------------------------------------------------------------------- discul

def _cale(nume):
    return os.path.join(DIR_MATERIALE, nume)


def _scrie_atomic(nume, octeti):
    """Fisier alaturat, fsync, apoi `os.replace`: un cititor vede ori fisierul vechi, ori pe cel nou."""
    os.makedirs(DIR_MATERIALE, exist_ok=True)
    cale = _cale(nume)
    tmp = '%s.%s.tmp' % (cale, secrets.token_hex(3))
    try:
        with open(tmp, 'wb') as fh:
            fh.write(octeti)
            fh.flush()
            os.fsync(fh.fileno())
        for incercare in range(5):               # Windows: un cititor deschis da PermissionError
            try:
                os.replace(tmp, cale)
                break
            except PermissionError:
                if incercare == 4:
                    raise
                time.sleep(0.1)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _citeste(nume):
    """(snapshot, octeti) de pe disc, sau (None, None) daca lipseste ori nu se poate citi. Un
    fisier stricat nu strica GET-ul: se logheaza, iar Torqa vede „fara colectare"."""
    try:
        with open(_cale(nume), 'rb') as fh:
            octeti = fh.read()
        snapshot = json.loads(octeti.decode('utf-8'))
    except FileNotFoundError:
        return None, None
    except (OSError, ValueError):                # ValueError acopera JSONDecodeError si UnicodeDecodeError
        logger.warning('Materiale: %s nu se poate citi; se ignora', nume, exc_info=True)
        return None, None
    if (not isinstance(snapshot, dict) or not isinstance(snapshot.get('proiecte'), list)
            or _data_ora(snapshot.get('generat')) is None):
        logger.warning('Materiale: %s are alta forma decat cea scrisa; se ignora', nume)
        return None, None
    return snapshot, octeti


def valideaza_incercare(corp):
    """Corpul `PUT /api/materiale/incercare` -> {la, rezultat, mesaj} (cheile necunoscute se pierd; `mesaj` taiat de
    spatii, null cand lipseste sau e gol). Ridica `EroareCorp` cu calea campului."""
    if not isinstance(corp, dict):
        raise EroareCorp('corpul trebuie sa fie un obiect JSON')
    la = corp.get('la')
    if _data_ora(la) is None:
        raise EroareCorp('la: trebuie sa fie data si ora ISO cu offset, ex. 2026-12-09T13:00:05+02:00')
    rezultat = corp.get('rezultat')
    if not isinstance(rezultat, str) or rezultat not in REZULTATE_INCERCARE:
        raise EroareCorp('rezultat: una din %s' % '|'.join(REZULTATE_INCERCARE))
    mesaj = corp.get('mesaj')
    if mesaj is not None:
        if not isinstance(mesaj, str):
            raise EroareCorp('mesaj: trebuie sa fie text sau null')
        mesaj = mesaj.strip()
        if len(mesaj) > MAX_MESAJ_INCERCARE:
            raise EroareCorp('mesaj: maximum %d de caractere' % MAX_MESAJ_INCERCARE)
    return {'la': la, 'rezultat': rezultat, 'mesaj': mesaj or None}


def _citeste_incercare():
    """Incercarea stocata, sau None daca lipseste, nu se poate citi ori nu mai respecta forma scrisa."""
    try:
        with open(_cale(INCERCARE), 'rb') as fh:
            stocat = json.loads(fh.read().decode('utf-8'))
        return valideaza_incercare(stocat)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError):        # EroareCorp e un ValueError
        logger.warning('Materiale: %s nu se poate citi; se ignora', INCERCARE, exc_info=True)
        return None


def incercare_de_aratat(curent):
    """Incercarea stocata cand `la` e strict dupa `generat` al snapshot-ului curent (comparate ca date cu fus), altfel None.
    Fara snapshot curent, orice incercare valida se arata: nu mai e ce s-o ascunda."""
    incercare = _citeste_incercare()
    if incercare is None:
        return None
    if curent is not None and not _data_ora(incercare['la']) > _data_ora(curent['generat']):
        return None
    return incercare


# --------------------------------------------------------------------------- marcajele

def _cheie_termen(r):
    return (r.get('ct'), r.get('cod_articol'), r.get('rezervat_din'))


def _cheie_necomandat(r):
    return (r.get('ct'), r.get('cod_articol'))


def _pe_chei(randuri, cheie, ordine):
    """{(cheie..., n): rand}. Randurile cu aceeasi cheie (acelasi articol pe acelasi CT, de mai
    multe ori) se numara in ordinea data de `ordine`, ca perechile dintre doua rulari sa fie stabile."""
    grupuri = {}
    for r in randuri:
        grupuri.setdefault(cheie(r), []).append(r)
    iesire = {}
    for k, grup in grupuri.items():
        for n, r in enumerate(sorted(grup, key=ordine)):
            iesire[k + (n,)] = r
    return iesire


def _ordine_termen(r):
    return (str(r.get('cantitate_restanta')), r.get('termen_confirmat') or '')


def _ordine_necomandat(r):
    return (str(r.get('cantitate_necomandata')),)


def _marcheaza(curente, anterioare, cheie, ordine, compara):
    """Pune `schimbare` pe fiecare rand curent si intoarce randurile anterioare care au disparut.
    `compara(rand, anterior)` intoarce un dict cu marcajul si valorile vechi, sau {}."""
    acum = _pe_chei(curente, cheie, ordine)
    inainte = _pe_chei(anterioare, cheie, ordine)
    for k, r in acum.items():
        vechi = inainte.get(k)
        if vechi is None:
            r['schimbare'] = 'nou'
        else:
            r.update(compara(r, vechi) or {'schimbare': None})
    return [dict(v) for k, v in inainte.items() if k not in acum]


def _compara_termen(r, vechi):
    if r.get('termen_confirmat') != vechi.get('termen_confirmat'):
        return {'schimbare': 'mutat', 'termen_anterior': vechi.get('termen_confirmat')}
    if r.get('cantitate_restanta') != vechi.get('cantitate_restanta'):
        return {'schimbare': 'cantitate', 'cantitate_anterioara': vechi.get('cantitate_restanta')}
    return {}


def _compara_necomandat(r, vechi):
    if r.get('cantitate_necomandata') != vechi.get('cantitate_necomandata'):
        return {'schimbare': 'cantitate', 'cantitate_anterioara': vechi.get('cantitate_necomandata')}
    return {}


def _compara_lm(r, vechi):
    if r.get('stare') != vechi.get('stare'):
        return {'schimbare': 'stare', 'stare_anterioara': vechi.get('stare')}
    return {}


def _cheie_mail(r):
    return (r.get('entry_id') or '', '' if r.get('entry_id') else r.get('data'),
            '' if r.get('entry_id') else r.get('subiect'))


def _proiect_cu_marcaje(p, anterior):
    """Copia proiectului pentru GET. Fara proiect in snapshot-ul anterior (proiect nou sau prima
    colectare), randurile nu primesc marcaj: totul ar fi „nou", adica zgomot."""
    p = json.loads(json.dumps(p))                # copie adanca: snapshot-ul citit nu se atinge
    for r in p['termene']:
        r['termen_neregulat'] = r.get('termen_confirmat') in TERMENE_NEREGULATE
    if anterior is None:
        for sectiune, _ in SECTIUNI:
            for r in p[sectiune]:
                r['schimbare'] = None
        p['disparute'] = {'lm': [], 'termene': [], 'necomandate': []}
        return p
    prev = {s: anterior.get(s) if isinstance(anterior.get(s), list) else [] for s, _ in SECTIUNI}
    disparute = {
        'termene': _marcheaza(p['termene'], prev['termene'], _cheie_termen, _ordine_termen, _compara_termen),
        'necomandate': _marcheaza(p['necomandate'], prev['necomandate'], _cheie_necomandat,
                                  _ordine_necomandat, _compara_necomandat),
        'lm': _marcheaza(p['lm'], prev['lm'], lambda r: (r.get('nr'),), lambda r: 0, _compara_lm),
    }
    for r in disparute['termene']:
        r['termen_neregulat'] = r.get('termen_confirmat') in TERMENE_NEREGULATE
    # Mailurile si alertele: doar „nou". Un mail iesit din fereastra colectorului sau o alerta
    # rezolvata nu sunt vesti de afisat.
    mailuri_vechi = {_cheie_mail(m) for m in prev['mailuri']}
    for m in p['mailuri']:
        m['schimbare'] = None if _cheie_mail(m) in mailuri_vechi else 'nou'
    alerte_vechi = {(a.get('tip'), a.get('ref')) for a in prev['alerte']}
    for a in p['alerte']:
        a['schimbare'] = None if (a.get('tip'), a.get('ref')) in alerte_vechi else 'nou'
    p['disparute'] = disparute
    return p


def _adauga_zi_lucratoare(moment):
    zi = moment + timedelta(days=1)
    while zi.weekday() >= 5:                      # sambata, duminica
        zi += timedelta(days=1)
    return zi


def _acum():
    return datetime.now(timezone.utc)


def e_vechi(generat, acum=None):
    """True cand de la colectarea `generat` (ISO cu offset) a trecut mai mult de o zi lucratoare,
    plus MARJA_VECHI. Vineri 08:00 ramane proaspata pana luni 10:00."""
    moment = _data_ora(generat)
    if moment is None:
        return True
    return (acum or _acum()) > _adauga_zi_lucratoare(moment) + MARJA_VECHI


# Statusul unui proiect inchis (labels.PROJECT_STATUSES): materialele lui nu mai sunt de urmarit.
STATUS_INCHIS = frozenset({'finalizat'})


def _date_proiecte(ids):
    """{id: {nume, client, locatie, status}} din baza, doar citire. O eroare de baza nu strica GET-ul."""
    if not ids:
        return {}
    try:
        conn = get_db()
        try:
            semne = ','.join('?' * len(ids))
            rows = conn.execute('SELECT id, nume, client, locatie, status FROM proiecte WHERE id IN (%s)' % semne,
                                list(ids)).fetchall()
        finally:
            conn.close()
    except Exception:
        logger.exception('Materiale: proiectele nu se pot citi din baza')
        return {}
    return {r['id']: {'nume': r['nume'], 'client': r['client'], 'locatie': r['locatie'],
                    'status': r['status']} for r in rows}


# --------------------------------------------------------------------------- bifele manuale

def _parseaza_bife(brut):
    """{proiect_id: {cod_bc: {stare, la}}} din textul din `app_settings`; {} la lipsa sau text stricat (o valoare
    stricata nu strica GET-ul si nu blocheaza o bifa noua: se logheaza si se rescrie la urmatoarea bifa)."""
    if not brut:
        return {}
    try:
        bife = json.loads(brut)
    except ValueError:
        logger.warning('Materiale: %s din app_settings nu e JSON; se ignora', CHEIE_BIFE)
        return {}
    return bife if isinstance(bife, dict) else {}


def citeste_bife(conn=None):
    """Bifele din `app_settings` (cu `conn` deschis de apelant, altfel pe conexiunea ei). O eroare de baza nu strica
    GET-ul si nici PUT-ul colectorului: se logheaza si se lucreaza fara bife."""
    try:
        if conn is None:
            return _parseaza_bife(get_app_setting(CHEIE_BIFE))
        rand = conn.execute('SELECT value FROM app_settings WHERE key = ?', (CHEIE_BIFE,)).fetchone()
        return _parseaza_bife(rand['value'] if rand else None)
    except sqlite3.Error:
        logger.exception('Materiale: bifele nu se pot citi din baza')
        return {}


def _forma_bifa(b):
    """True cand `b` are forma scrisa de PUT-ul bifei: {stare din NIVEL_BIFA, la text, ...}."""
    return (isinstance(b, dict) and isinstance(b.get('stare'), str) and b['stare'] in NIVEL_BIFA
            and isinstance(b.get('la'), str))


def _stare_colector(rand):
    """Ce spune colectorul pe un rand din `materiale`: perechea (stare, termen) pe care o memoreaza bifa."""
    return {'stare': rand.get('stare'), 'termen': rand.get('termen')}


def _memorie(b):
    """Memoria bifei (`colector`), sau None la o bifa veche, fara ea (scrisa inainte de memorie)."""
    m = b.get('colector')
    return {'stare': m.get('stare'), 'termen': m.get('termen')} if isinstance(m, dict) else None


def _expirata(b, rand):
    """True cand bifa `b` (forma buna) nu mai are rost pe randul `rand`: colectorul a schimbat starea sau termenul fata
    de memorie (alta comanda pe acelasi cod) si nu e starea bifei. Fara memorie sau fara rand nu expira."""
    mem = _memorie(b)
    return (mem is not None and isinstance(rand, dict) and rand.get('stare') != b['stare']
            and mem != _stare_colector(rand))


def _bifa_valida(bife_proiect, cod_bc, rand=None):
    """{stare, la} pentru `cod_bc` (memoria nu se arata), sau None cand lipseste, n-are forma scrisa de PUT-ul bifei
    ori, cu `rand` dat, a expirat fata de ce spune colectorul acum (curatarea din baza poate intarzia)."""
    b = bife_proiect.get(cod_bc) if isinstance(bife_proiect, dict) and isinstance(cod_bc, str) else None
    if not _forma_bifa(b) or _expirata(b, rand):
        return None
    return {'stare': b['stare'], 'la': b['la']}


def _rand_din(materiale, cod_bc):
    """Primul rand din `materiale` cu `cod_bc`, sau None (lista lipsa sau fara el)."""
    if not isinstance(materiale, list):
        return None
    return next((m for m in materiale if isinstance(m, dict) and m.get('cod_bc') == cod_bc), None)


def mentine_bife(bife, snapshot):
    """(bife_noi, schimbat): bifele {proiect_id: {cod_bc: bifa}} puse la zi cu un snapshot nou, fara sa se scrie ceva.
    Un articol sau un proiect iesit din snapshot isi pierde bifa. Cand starea sau termenul colectorului difera de
    memorie: bifa expira (se sterge) daca colectorul nu e la starea ei, altfel memoria se actualizeaza; o bifa fara
    memorie o primeste acum. Ce n-are forma scrisa de PUT-ul bifei, si proiectele din snapshot fara lista
    `materiale`, nu se ating (nu se poate spune ca sunt orfane). Idempotent; nu modifica `bife`."""
    proiecte = {p['proiect_id']: p for p in snapshot.get('proiecte', [])
                if isinstance(p, dict) and isinstance(p.get('proiect_id'), str)}
    noi, schimbat = {}, False
    for pid, pe_proiect in bife.items():
        p = proiecte.get(pid)
        if not isinstance(pe_proiect, dict) or (p is not None and not isinstance(p.get('materiale'), list)):
            noi[pid] = pe_proiect
            continue
        if p is None:                                     # proiect iesit din snapshot
            schimbat = True
            continue
        pastrate = {}
        for cod, b in pe_proiect.items():
            if not _forma_bifa(b):
                pastrate[cod] = b
                continue
            rand = _rand_din(p['materiale'], cod)
            if rand is None:                              # articol iesit din snapshot
                schimbat = True
                continue
            if _memorie(b) != _stare_colector(rand):
                if _expirata(b, rand):                    # alta comanda pe acelasi cod
                    schimbat = True
                    continue
                b = dict(b, colector=_stare_colector(rand))
                schimbat = True
            pastrate[cod] = b
        if pastrate:
            noi[pid] = pastrate
        else:
            schimbat = True
    return noi, schimbat


def _scrie_bife(conn, bife):
    conn.execute(
        'INSERT INTO app_settings (key, value, updated_at) VALUES (?, ?, ?) '
        'ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at',
        (CHEIE_BIFE, json.dumps(bife, ensure_ascii=False), datetime.now().isoformat()))


def _mentine_bife_in_baza(snapshot):
    """Scrie in `app_settings` ce da `mentine_bife` pentru snapshot-ul tocmai scris. Citirea si scrierea sunt intr-o
    tranzactie (BEGIN IMMEDIATE), ca o bifa pusa chiar acum sa nu se piarda. Fara cheie, cu o valoare stricata sau fara
    schimbare nu scrie nimic. O eroare de baza se logheaza si nu strica colectarea: la citire o bifa expirata se
    ignora oricum, iar curatarea se reia la colectarea urmatoare."""
    conn = get_db()
    try:
        conn.execute('BEGIN IMMEDIATE')
        rand = conn.execute('SELECT value FROM app_settings WHERE key = ?', (CHEIE_BIFE,)).fetchone()
        try:
            bife = json.loads(rand['value']) if rand and rand['value'] else None
        except ValueError:
            bife = None
        if isinstance(bife, dict):
            noi, schimbat = mentine_bife(bife, snapshot)
            if schimbat:
                _scrie_bife(conn, noi)
        conn.commit()
    except sqlite3.Error:
        conn.rollback()
        logger.exception('Materiale: bifele nu s-au putut pune la zi dupa colectare')
    finally:
        conn.close()


# --------------------------------------------------------------------------- alertele luate in seama

def cheie_alerta(a):
    """`tip|ref`, cheia sub care se tine minte o alerta (aceeasi pereche ca id-ul taskului ei); None cand alerta n-are
    `tip` sau `ref` text (alerte trimise de un colector vechi), deci nu se poate lua in seama."""
    if not isinstance(a, dict):
        return None
    tip, ref = a.get('tip'), a.get('ref')
    if not isinstance(tip, str) or not tip or not isinstance(ref, str) or not ref:
        return None
    return '%s|%s' % (tip, ref)


def semn_alerta(a):
    """Ce „spune" alerta, dincolo de cheie: la alertele de livrare lista de materiale cu termenele (alt material sau alt
    termen = alta alerta; startul perioadei e deja in `ref`). La celelalte '', fiindca textul lor numara zilele scurse
    si s-ar schimba in fiecare zi."""
    if a.get('tip') not in TIPURI_ALERTA_START:
        return ''
    text = a.get('text') if isinstance(a.get('text'), str) else ''
    return '%s|%s' % (a.get('n'), text.split(': ', 1)[1] if ': ' in text else text)


def _forma_vazuta(v):
    return isinstance(v, dict) and isinstance(v.get('la'), str) and isinstance(v.get('semn'), str)


def citeste_vazute(conn=None):
    """Marcajele din `app_settings` ({proiect_id: {"tip|ref": {la, semn}}}); {} la lipsa, text stricat sau eroare de
    baza (se logheaza, GET-ul merge fara ele)."""
    try:
        if conn is None:
            brut = get_app_setting(CHEIE_VAZUTE)
        else:
            rand = conn.execute('SELECT value FROM app_settings WHERE key = ?', (CHEIE_VAZUTE,)).fetchone()
            brut = rand['value'] if rand else None
    except sqlite3.Error:
        logger.exception('Materiale: alertele luate in seama nu se pot citi din baza')
        return {}
    if not brut:
        return {}
    try:
        vazute = json.loads(brut)
    except ValueError:
        logger.warning('Materiale: %s din app_settings nu e JSON; se ignora', CHEIE_VAZUTE)
        return {}
    return vazute if isinstance(vazute, dict) else {}


def _scrie_vazute(conn, vazute):
    conn.execute(
        'INSERT INTO app_settings (key, value, updated_at) VALUES (?, ?, ?) '
        'ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at',
        (CHEIE_VAZUTE, json.dumps(vazute, ensure_ascii=False), datetime.now().isoformat()))


def aplica_vazute(p, vazute_proiect):
    """Pune `vazuta: {la}` pe alertele proiectului `p` (copia pentru GET) luate in seama si neschimbate de atunci. Se
    cheama dupa `realinia_alerte_start`, ca semnul sa fie al alertei care se arata."""
    if not isinstance(vazute_proiect, dict) or not isinstance(p.get('alerte'), list):
        return
    for a in p['alerte']:
        v = vazute_proiect.get(cheie_alerta(a))
        if _forma_vazuta(v) and v['semn'] == semn_alerta(a):
            a['vazuta'] = {'la': v['la']}


def mentine_vazute(vazute, snapshot):
    """(vazute_noi, schimbat): marcajele puse la zi cu un snapshot nou, fara sa se scrie ceva. Pleaca marcajul unei alerte
    care nu mai e in colectare (cauza a disparut), al uneia care spune altceva (`semn_alerta`) si al unui proiect iesit
    din snapshot. Un proiect din snapshot fara lista `alerte` nu se atinge. Idempotent; nu modifica `vazute`."""
    proiecte = {p['proiect_id']: p for p in snapshot.get('proiecte', [])
                if isinstance(p, dict) and isinstance(p.get('proiect_id'), str)}
    noi, schimbat = {}, False
    for pid, pe_proiect in vazute.items():
        p = proiecte.get(pid)
        if not isinstance(pe_proiect, dict) or (p is not None and not isinstance(p.get('alerte'), list)):
            noi[pid] = pe_proiect
            continue
        if p is None:
            schimbat = True
            continue
        semne = {cheie_alerta(a): semn_alerta(a) for a in p['alerte'] if cheie_alerta(a)}
        pastrate = {k: v for k, v in pe_proiect.items()
                    if not _forma_vazuta(v) or semne.get(k) == v['semn']}
        if len(pastrate) != len(pe_proiect):
            schimbat = True
        if pastrate:
            noi[pid] = pastrate
    return noi, schimbat


def _mentine_vazute_in_baza(snapshot):
    """Scrie in `app_settings` ce da `mentine_vazute` pentru snapshot-ul tocmai scris, intr-o tranzactie (ca la bife). O
    eroare de baza se logheaza si nu strica colectarea: la citire un marcaj nepotrivit se ignora oricum."""
    conn = get_db()
    try:
        conn.execute('BEGIN IMMEDIATE')
        vazute = citeste_vazute(conn)
        if vazute:
            noi, schimbat = mentine_vazute(vazute, snapshot)
            if schimbat:
                _scrie_vazute(conn, noi)
        conn.commit()
    except sqlite3.Error:
        conn.rollback()
        logger.exception('Materiale: alertele luate in seama nu s-au putut pune la zi dupa colectare')
    finally:
        conn.close()


def _nivel(stare):
    return NIVEL_BIFA.get(stare, 0) if isinstance(stare, str) else 0


def _scade(rezumat, camp, cheie=None):
    """Scade 1 din rezumat[camp] (sau din rezumat[camp][cheie]); un contor ajuns la 0 pe stare dispare, ca la colector."""
    tinta = rezumat.get(camp)
    if cheie is None:
        if isinstance(tinta, int) and not isinstance(tinta, bool):
            rezumat[camp] = max(0, tinta - 1)
    elif isinstance(tinta, dict) and isinstance(tinta.get(cheie), int):
        tinta[cheie] -= 1
        if tinta[cheie] <= 0:
            del tinta[cheie]


def aplica_bife(p, bife_proiect):
    """Aplica pe loc (pe copia proiectului pentru GET) bifele manuale. Fiecare rand cu bifa valida primeste `bifa:
    {stare, la}`. Cand nivelul bifei e peste starea colectorului (livrat > la_destinatie > orice altceva), randul
    primeste `stare` = bifa, `stare_colector` = starea trimisa de colector si `intarziat` = false, iar `rezumat`
    se ajusteaza (pe_stare, intarziate, dupa_start/aproape_start, urmatoarea, ultima_asteptata). Colectorul a
    ajuns deja la nivelul bifei sau peste: `stare` ramane a lui, `bifa` apare tot. Orice rand cu bifa iese din
    marcajul fata de start (`fata_de_start` null, `dupa_start` / `aproape_start` scad): snapshot-ul il pastreaza pe
    cel real, ca scoaterea bifei sa-l gaseasca la loc. O bifa expirata (alta comanda pe acelasi cod, vezi
    `mentine_bife`) nu se aplica. Bifele pe randuri care nu mai sunt in snapshot nu se ating (le curata colectorul)."""
    materiale = p.get('materiale')
    if not bife_proiect or not isinstance(materiale, list):
        return
    rez = p.get('rezumat') if isinstance(p.get('rezumat'), dict) else None
    schimbate = set()
    for m in materiale:
        if not isinstance(m, dict):
            continue
        bifa = _bifa_valida(bife_proiect, m.get('cod_bc'), m)
        if bifa is None:
            continue
        m['bifa'] = bifa
        veche = m.get('stare')
        era_intarziat, era_start = bool(m.get('intarziat')), m.get('fata_de_start')
        if era_start in ('dupa', 'aproape'):
            m['fata_de_start'] = None
            if rez is not None:
                _scade(rez, 'dupa_start' if era_start == 'dupa' else 'aproape_start')
        if _nivel(bifa['stare']) <= _nivel(veche):
            continue
        m['stare_colector'] = veche
        m['stare'] = bifa['stare']
        m['intarziat'] = False
        schimbate.add(m['cod_bc'])
        if rez is None:
            continue
        pe = rez.get('pe_stare')
        if isinstance(pe, dict):
            if isinstance(veche, str):
                _scade(rez, 'pe_stare', veche)
            n = pe.get(bifa['stare'], 0)
            pe[bifa['stare']] = (n if isinstance(n, int) else 0) + 1
        if era_intarziat:
            _scade(rez, 'intarziate')
    if not schimbate or rez is None:
        return
    # Ca `$viitoare` din colector: stare care inca asteapta, cu termen, nu intarziata; cea mai apropiata e „urmatoarea".
    viitoare = sorted((m for m in materiale if isinstance(m, dict) and m.get('stare') in STARI_IN_CURS
                       and m.get('termen') and not m.get('intarziat')), key=lambda m: str(m['termen']))
    urm = rez.get('urmatoarea')
    if isinstance(urm, dict) and isinstance(urm.get('cod_bc'), str) and urm['cod_bc'] in schimbate:
        n = viitoare[0] if viitoare else None
        rez['urmatoarea'] = ({'data': n.get('termen'), 'tip': n.get('termen_tip'), 'stare': n.get('stare'),
                              'descriere': n.get('descriere'), 'cod_bc': n.get('cod_bc')} if n else None)
    if 'ultima_asteptata' in rez:
        rez['ultima_asteptata'] = viitoare[-1]['termen'] if viitoare else None


TIPURI_ALERTA_START = ('livrare_dupa_start', 'livrare_aproape_start')


def realinia_alerte_start(p, bife_proiect=None):
    """Aliniaza alertele de livrare fata de start ale proiectului `p` (copia pentru GET, dupa `aplica_bife`) cu bifele de
    acum: un articol bifat iese din `livrare_dupa_start` / `livrare_aproape_start`, unul cu bifa scoasa intre timp
    intra la loc, fara sa astepte colectarea urmatoare (decizia 2026-11-26). Aceeasi regula si aceeasi perioada ca la PUT
    (`rezumat.perioada`, cea cu care a calculat colectarea alertele), deci textul e cel pe care l-ar scrie PUT-ul cu
    bifele de acum. Nu atinge celelalte alerte, taskurile (create la PUT, nu se sterg) si rezumatul (il ajusteaza
    `aplica_bife`). Fara `rezumat.perioada` (colectare fara perioada, sau alerte trimise de colector) nu face nimic."""
    rez, alerte, materiale = p.get('rezumat'), p.get('alerte'), p.get('materiale')
    perioada = rez.get('perioada') if isinstance(rez, dict) else None
    if not isinstance(perioada, dict) or not isinstance(alerte, list) or not isinstance(materiale, list):
        return
    # `bifa` o pune `aplica_bife` doar pe randul cu bifa valida; `alerte_start` lucreaza pe copii, ca sa nu refaca
    # marcajele `fata_de_start` pe care `aplica_bife` tocmai le-a scos de pe randurile bifate
    valide = {m['cod_bc']: m['bifa'] for m in materiale if isinstance(m, dict) and isinstance(m.get('cod_bc'), str)
              and isinstance(m.get('bifa'), dict)}
    noi = materiale_alerte.alerte_start([dict(m) for m in materiale if isinstance(m, dict)], perioada, valide)
    vechi = {(a.get('tip'), a.get('ref')): a for a in alerte if isinstance(a, dict) and a.get('tip') in TIPURI_ALERTA_START}
    for a in noi:
        a['schimbare'] = (vechi.get((a['tip'], a['ref'])) or {}).get('schimbare')
    p['alerte'] = [a for a in alerte if not (isinstance(a, dict) and a.get('tip') in TIPURI_ALERTA_START)] + noi


def vedere(curent, anterior, acum=None, bife=None, vazute=None):
    """Raspunsul GET din cele doua snapshot-uri (oricare poate fi None) si bifele manuale
    ({proiect_id: {cod_bc: {stare, la}}}, vezi `aplica_bife`). `vazute`: alertele luate in seama (`aplica_vazute`)."""
    if curent is None:
        return {'generat': None, 'comparat_cu': None, 'vechi': True, 'sursa': {}, 'proiecte': [], 'pontaj_mele': None,
                'finalizate': []}
    prev_pe_id = {}
    if anterior is not None:
        for p in anterior.get('proiecte', []):
            if isinstance(p, dict) and isinstance(p.get('proiect_id'), str):
                prev_pe_id[p['proiect_id']] = p
    fin = [p for p in (curent.get('finalizate') or []) if isinstance(p, dict) and isinstance(p.get('proiect_id'), str)]
    din_baza = _date_proiecte([p['proiect_id'] for p in curent['proiecte']] + [p['proiect_id'] for p in fin])
    proiecte = []
    for p in curent['proiecte']:
        # un proiect inchis dupa colectare iese din lista acum, nu la urmatoarea colectare (care poate intarzia zile, in delegatie)
        if (din_baza.get(p['proiect_id']) or {}).get('status') in STATUS_INCHIS:
            continue
        q = _proiect_cu_marcaje(p, prev_pe_id.get(p['proiect_id']))
        bife_proiect = bife.get(p['proiect_id']) if isinstance(bife, dict) else None
        aplica_bife(q, bife_proiect)
        if (curent.get('sursa') or {}).get('alerte') == 'server':
            realinia_alerte_start(q, bife_proiect)
        aplica_vazute(q, vazute.get(p['proiect_id']) if isinstance(vazute, dict) else None)
        q['proiect'] = din_baza.get(p['proiect_id'])        # None: proiect sters intre timp
        proiecte.append(q)
    return {
        'generat': curent['generat'],
        'comparat_cu': anterior['generat'] if anterior is not None else None,
        'vechi': e_vechi(curent['generat'], acum),
        'sursa': curent.get('sursa') or {},
        'proiecte': proiecte,
        'pontaj_mele': curent.get('pontaj_mele'),     # trece neschimbat; None cand colectorul nu l-a trimis
        # finalizatele inca deschise in BC; unul redeschis in dashboard intre timp apare la urmatoarea colectare in `proiecte`
        'finalizate': [dict(p, proiect=din_baza.get(p['proiect_id'])) for p in fin
                       if (din_baza.get(p['proiect_id']) or {}).get('status') in STATUS_INCHIS],
    }


# --------------------------------------------------------------------------- rutele

@materiale_bp.route('/api/materiale', methods=['PUT'])
@login_required
def put_materiale():
    """Inlocuieste snapshot-ul materialelor. Sesiune sau Bearer `PIF_API_TOKEN`; tokenul de
    dispozitiv doar citeste (`DEVICE_TOKEN_READ_ONLY`). Idempotent: aceeasi cerere de doua ori
    lasa aceleasi fisiere. Un snapshot mai vechi decat cel curent da 409 si nu se scrie.
    Dupa scrierea snapshot-ului se pun la zi bifele manuale din `app_settings` (`mentine_bife`): expira cele pe care
    colectarea le contrazice si se scot cele ale articolelor sau proiectelor iesite.
    Raspuns: {ok, proiecte, rotit}; cu `sursa.alerte = "server"` si {alerte, taskuri: {noi, existente, sarite}}."""
    if request.content_length is not None and request.content_length > MAX_CORP:
        return jsonify({'error': 'corp prea mare (maxim 2 MB)'}), 413
    brut = request.stream.read(MAX_CORP + 1)      # si fara Content-Length (chunked) plafonul ramane
    if len(brut) > MAX_CORP:
        return jsonify({'error': 'corp prea mare (maxim 2 MB)'}), 413
    try:
        corp = json.loads(brut.decode('utf-8'))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return jsonify({'error': 'Body JSON invalid sau lipsa'}), 400
    try:
        snapshot = valideaza_snapshot(corp)
    except EroareCorp as e:
        logger.warning('Materiale: snapshot respins: %s', e)
        return jsonify({'error': str(e)}), 400

    curent, octeti_curent = _citeste(CURENT)
    nou = _data_ora(snapshot['generat'])
    rotit = False
    if curent is not None:
        vechi = _data_ora(curent['generat'])
        if nou < vechi:
            return jsonify({'error': 'snapshot mai vechi decat cel curent (%s)' % curent['generat']}), 409
        # Ziua locala din string (primele 10 caractere), ca la calendarul Outlook.
        rotit = snapshot['generat'][:10] != curent['generat'][:10]

    # Alertele pe server (din 2026-11-17): doar cand colectorul o cere, ca un colector vechi sa nu piarda nimic.
    pe_server = snapshot['sursa'].get('alerte') == 'server'
    taskuri, conn = [], None
    if pe_server:
        try:
            conn = get_db()
            cur = conn.cursor()
            # Alertele se calculeaza cu bifele ramase dupa aceasta colectare (cele expirate sau orfane nu mai conteaza).
            taskuri = materiale_alerte.calculeaza(
                snapshot, lambda pid, azi: materiale_alerte.perioada_urmatoare(cur, pid, azi),
                mentine_bife(citeste_bife(conn), snapshot)[0])
        except Exception:
            logger.exception('Materiale: calculul alertelor a picat')
            if conn is not None:
                conn.close()
            return jsonify({'error': 'Alertele nu s-au putut calcula; snapshot-ul nu s-a scris.'}), 500
    try:
        if rotit:
            _scrie_atomic(ANTERIOR, octeti_curent)
        _scrie_atomic(CURENT, json.dumps(snapshot, ensure_ascii=False).encode('utf-8'))
    except OSError:
        logger.exception('Materiale: scrierea snapshot-ului a esuat pe disc')
        if conn is not None:
            conn.close()
        return jsonify({'error': 'Eroare pe disc la salvarea snapshot-ului.'}), 500
    _mentine_bife_in_baza(snapshot)                # bifele expirate si orfane, dupa ce snapshot-ul nou e pe disc
    _mentine_vazute_in_baza(snapshot)              # la fel alertele luate in seama: cele disparute sau schimbate
    raspuns = {'ok': True, 'proiecte': len(snapshot['proiecte']), 'rotit': rotit}
    if pe_server:
        raspuns['alerte'] = sum(len(p['alerte']) for p in snapshot['proiecte'])
        try:
            noi, existente, sarite = materiale_alerte.creeaza_taskuri(conn, taskuri)
            raspuns['taskuri'] = {'noi': noi, 'existente': existente, 'sarite': sarite}
        except Exception:
            logger.exception('Materiale: taskurile alertelor nu s-au putut scrie')
            raspuns['taskuri'] = {'eroare': 'taskurile alertelor nu s-au scris; reiau la urmatoarea colectare'}
        finally:
            conn.close()
    return jsonify(raspuns)


@materiale_bp.route('/api/materiale', methods=['GET'])
@login_required
def get_materiale():
    """Ultima colectare, cu marcajele fata de ultima colectare dintr-o zi anterioara. Fara
    colectare (sau cu fisierul stricat): `generat` null, `proiecte` [], tot 200. `incercare`: ultima incercare esuata a
    colectorului cat e mai noua decat `generat`, altfel null (`incercare_de_aratat`)."""
    curent, _ = _citeste(CURENT)
    anterior, _ = _citeste(ANTERIOR) if curent is not None else (None, None)
    raspuns = vedere(curent, anterior, bife=citeste_bife() if curent is not None else None,
                     vazute=citeste_vazute() if curent is not None else None)
    raspuns['incercare'] = incercare_de_aratat(curent)
    return jsonify(raspuns)


@materiale_bp.route('/api/materiale/incercare', methods=['PUT'])
@login_required
def put_incercare():
    """Colectorul raporteaza o incercare esuata: `{la, rezultat: "fara-retea"|"eroare", mesaj?}` (`la` ISO cu offset, `mesaj`
    cel mult 300 de caractere). Aceeasi autentificare ca `PUT /api/materiale` (sesiune sau Bearer `PIF_API_TOKEN`; tokenul de
    dispozitiv doar citeste, `DEVICE_TOKEN_READ_ONLY`). Cheile necunoscute se pierd; 400 cu calea campului la corp invalid.
    Se scrie ca `incercare.json` (atomic) si inlocuieste incercarea de dinainte; aceeasi cerere de doua ori lasa acelasi fisier.
    Nu atinge snapshot-ul. `GET /api/materiale` o arata cat e mai noua decat `generat`.
    Raspuns: {ok: true, incercare: {la, rezultat, mesaj}}."""
    if request.content_length is not None and request.content_length > MAX_CORP_INCERCARE:
        return jsonify({'error': 'corp prea mare'}), 413
    brut = request.stream.read(MAX_CORP_INCERCARE + 1)
    if len(brut) > MAX_CORP_INCERCARE:
        return jsonify({'error': 'corp prea mare'}), 413
    try:
        corp = json.loads(brut.decode('utf-8'))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return jsonify({'error': 'Body JSON invalid sau lipsa'}), 400
    try:
        incercare = valideaza_incercare(corp)
    except EroareCorp as e:
        logger.warning('Materiale: incercare respinsa: %s', e)
        return jsonify({'error': str(e)}), 400
    try:
        _scrie_atomic(INCERCARE, json.dumps(incercare, ensure_ascii=False).encode('utf-8'))
    except OSError:
        logger.exception('Materiale: scrierea incercarii a esuat pe disc')
        return jsonify({'error': 'Eroare pe disc la salvarea incercarii.'}), 500
    return jsonify({'ok': True, 'incercare': incercare})


def _eroare_bifa(mesaj, status):
    logger.warning('Materiale: bifa respinsa (%d): %s', status, mesaj)
    return jsonify({'error': mesaj}), status


def _rand_din_snapshot(pid, cod):
    """(None, rand) cand articolul `cod` e in `proiecte[].materiale` din snapshot-ul curent; altfel (mesaj 409, None)."""
    curent, _ = _citeste(CURENT)
    if curent is None:
        return 'nu exista snapshot curent al materialelor', None
    proiect = next((p for p in curent['proiecte'] if isinstance(p, dict) and p.get('proiect_id') == pid), None)
    if proiect is None:
        return 'proiect_id: proiectul nu e in snapshot-ul curent', None
    rand = _rand_din(proiect.get('materiale'), cod)
    if rand is None:
        return 'cod_bc: articolul nu e in materialele proiectului din snapshot-ul curent', None
    return None, rand


@materiale_bp.route('/api/materiale/bifa', methods=['PUT'])
@login_required
def put_bifa():
    """Bifa manuala a lui Ion pe un articol: `{proiect_id, cod_bc, stare}`, `stare` din `la_destinatie|livrat` sau
    null (scoate bifa). Sesiune, `PIF_API_TOKEN` sau tokenul de dispozitiv (Torqa; ruta nu e in
    `DEVICE_TOKEN_READ_ONLY`, care e exact-match pe `/api/materiale`). 400 cu mesaj pe camp la corp invalid; 409 fara
    snapshot curent sau cand proiectul / `cod_bc` nu sunt in `proiecte[].materiale` din el; exceptie, scoaterea
    (`stare: null`) a unei bife care exista stocata e 200 chiar si fara articol sau snapshot (bifa unui articol iesit
    se poate scoate). Bifa memoreaza `colector: {stare, termen}` din snapshot (vezi `mentine_bife`), fara sa-l arate.
    Idempotent: aceeasi stare de doua ori lasa bifa (si `la`) neatinse; null pe un articol fara bifa, dar in snapshot,
    e tot 200; o bifa expirata nu conteaza ca existenta. Citirea si scrierea din `app_settings` sunt intr-o tranzactie
    (BEGIN IMMEDIATE), ca doua bife simultane sa nu se strice intre ele.
    Raspuns: {ok: true, bifa: {stare, la} | null}."""
    if request.content_length is not None and request.content_length > MAX_CORP_BIFA:
        return jsonify({'error': 'corp prea mare'}), 413
    corp = request.get_json(silent=True)
    if not isinstance(corp, dict):
        return _eroare_bifa('Body JSON invalid sau lipsa', 400)
    pid, cod, stare = corp.get('proiect_id'), corp.get('cod_bc'), corp.get('stare')
    if not isinstance(pid, str) or not _RE_ID.fullmatch(pid):
        return _eroare_bifa('proiect_id: id-ul din /api/proiecte (1-64 de caractere A-Z a-z 0-9 _ -)', 400)
    if not isinstance(cod, str) or not cod.strip() or len(cod) > MAX_TEXT:
        return _eroare_bifa('cod_bc: text nevid, cel mult %d de caractere' % MAX_TEXT, 400)
    if 'stare' not in corp:                       # null scoate bifa; lipsa campului e o greseala, nu o scoatere
        return _eroare_bifa('stare: lipseste; una din %s sau null' % '|'.join(NIVEL_BIFA), 400)
    if stare is not None and (not isinstance(stare, str) or stare not in NIVEL_BIFA):
        return _eroare_bifa('stare: una din %s sau null' % '|'.join(NIVEL_BIFA), 400)

    eroare, rand_snapshot = _rand_din_snapshot(pid, cod)
    if eroare and stare is not None:
        return _eroare_bifa(eroare, 409)

    conn = get_db()
    try:
        conn.execute('BEGIN IMMEDIATE')
        rand = conn.execute('SELECT value FROM app_settings WHERE key = ?', (CHEIE_BIFE,)).fetchone()
        bife = _parseaza_bife(rand['value'] if rand else None)
        pe_proiect = bife.get(pid) if isinstance(bife.get(pid), dict) else {}
        if stare is None:
            if eroare and cod not in pe_proiect:      # scoaterea merge si pentru un articol iesit, daca bifa exista
                conn.rollback()
                return _eroare_bifa(eroare, 409)
            rezultat = None
            schimbat = cod in pe_proiect
            pe_proiect.pop(cod, None)
        else:
            existenta = _bifa_valida(pe_proiect, cod, rand_snapshot)    # una expirata nu e „aceeasi bifa"
            if existenta is not None and existenta['stare'] == stare:
                rezultat, schimbat = existenta, False
            else:
                rezultat = {'stare': stare, 'la': _acum().astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}
                pe_proiect[cod] = dict(rezultat, colector=_stare_colector(rand_snapshot))
                schimbat = True
        if schimbat:
            if pe_proiect:
                bife[pid] = pe_proiect
            else:
                bife.pop(pid, None)
            _scrie_bife(conn, bife)
        conn.commit()
    except sqlite3.OperationalError:
        conn.rollback()
        logger.exception('Materiale: baza ocupata la scrierea bifei')
        return jsonify({'error': 'Baza de date e ocupata; reincearca.'}), 503
    finally:
        conn.close()
    return jsonify({'ok': True, 'bifa': rezultat})


def _eroare_alerta(mesaj, status):
    logger.warning('Materiale: alerta luata in seama respinsa (%d): %s', status, mesaj)
    return jsonify({'error': mesaj}), status


@materiale_bp.route('/api/materiale/alerta', methods=['PUT'])
@login_required
def put_alerta():
    """Ion ia in seama o alerta din Materials, sau o aduce inapoi: `{proiect_id, tip, ref, vazuta: true|false}`, cu `tip`
    si `ref` cum le da `GET /api/materiale` pe alerta. Aceeasi autentificare ca bifa (sesiune, `PIF_API_TOKEN` sau
    tokenul de dispozitiv). 400 cu numele campului la corp invalid; 409 la `vazuta: true` cand alerta nu e in ce arata
    GET-ul acum. `false` e 200 si fara marcaj. Idempotent: a doua oara pe aceeasi alerta neschimbata pastreaza ora
    `la`. Nu atinge snapshot-ul si nici taskul alertei. Raspuns: {ok: true, vazuta: {la} | null}."""
    if request.content_length is not None and request.content_length > MAX_CORP_BIFA:
        return jsonify({'error': 'corp prea mare'}), 413
    corp = request.get_json(silent=True)
    if not isinstance(corp, dict):
        return _eroare_alerta('Body JSON invalid sau lipsa', 400)
    pid, tip, ref, vazuta = corp.get('proiect_id'), corp.get('tip'), corp.get('ref'), corp.get('vazuta')
    if not isinstance(pid, str) or not _RE_ID.fullmatch(pid):
        return _eroare_alerta('proiect_id: id-ul din /api/proiecte (1-64 de caractere A-Z a-z 0-9 _ -)', 400)
    for nume, val in (('tip', tip), ('ref', ref)):
        if not isinstance(val, str) or not val.strip() or len(val) > MAX_TEXT:
            return _eroare_alerta('%s: text nevid, cel mult %d de caractere' % (nume, MAX_TEXT), 400)
    if not isinstance(vazuta, bool):
        return _eroare_alerta('vazuta: true sau false', 400)
    cheie = '%s|%s' % (tip, ref)

    semn = None
    if vazuta:
        curent, _ = _citeste(CURENT)
        anterior, _ = _citeste(ANTERIOR) if curent is not None else (None, None)
        proiect = next((p for p in vedere(curent, anterior, bife=citeste_bife())['proiecte']
                        if p.get('proiect_id') == pid), None) if curent is not None else None
        alerta = next((a for a in (proiect or {}).get('alerte') or [] if cheie_alerta(a) == cheie), None)
        if alerta is None:
            return _eroare_alerta('alerta nu e in colectarea curenta a proiectului', 409)
        semn = semn_alerta(alerta)

    conn = get_db()
    try:
        conn.execute('BEGIN IMMEDIATE')
        vazute = citeste_vazute(conn)
        pe_proiect = vazute.get(pid) if isinstance(vazute.get(pid), dict) else {}
        existenta = pe_proiect.get(cheie)
        if not vazuta:
            rezultat, schimbat = None, cheie in pe_proiect
            pe_proiect.pop(cheie, None)
        elif _forma_vazuta(existenta) and existenta['semn'] == semn:
            rezultat, schimbat = {'la': existenta['la']}, False
        else:
            rezultat = {'la': _acum().astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}
            pe_proiect[cheie] = dict(rezultat, semn=semn)
            schimbat = True
        if schimbat:
            if pe_proiect:
                vazute[pid] = pe_proiect
            else:
                vazute.pop(pid, None)
            _scrie_vazute(conn, vazute)
        conn.commit()
    except sqlite3.OperationalError:
        conn.rollback()
        logger.exception('Materiale: baza ocupata la scrierea alertei luate in seama')
        return jsonify({'error': 'Baza de date e ocupata; reincearca.'}), 503
    finally:
        conn.close()
    return jsonify({'ok': True, 'vazuta': rezultat})
