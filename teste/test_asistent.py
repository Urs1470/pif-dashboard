"""Contractul `/api/asistent` v1: registrul, actiunile, firul si tokenurile push.

Ce se pazeste, tacut daca se strica:
  - registrul: un corp care iese din contract da 400 cu calea campului si NU atinge registrul curent;
    `generat` mai vechi da 409; aceeasi cerere de doua ori lasa acelasi fisier; niciun `.tmp` ramas;
  - `GET /api/asistent` arata doar itemii activi (nou, vazut, amanat cu termenul trecut); gata,
    ignorat, la_claude si amanat in viitor raman ascunse; fara registru: `generat = null`, `items = []`;
  - tokenul de DISPOZITIV primeste 403 pe cele sase rute ale asistentului (inclusiv `cine=asistent` pe
    `POST /fir`) si trece pe rutele Torqa; fara autentificare: 401;
  - actiunea: itemul trebuie sa existe (404), actiunea sa fie a lui (400), `nu_util` mereu permis, a doua
    actiune cat prima asteapta da 409, consumul: 404 necunoscut, 409 a doua oara; asteapta -> consumat;
    un item referit de un mesaj al asistentului din fir e actionabil si fara registru (clasa `ActiuniDinFir`);
  - firul: mesajul lui Ion intra `nou` (`cine` forțat `ion`), a 31-a pe ora da 429, ciclul nou ->
    preluat -> gata|eroare si tranzitiile interzise (409), 404 necunoscut, aceeasi stare = 200 fara rescriere;
  - push: fara cheie `fcm_neconfigurat`, fara tokenuri `fara_tokenuri`, o eroare FCM (si o exceptie) nu da 5xx,
    ci `erori`; `UNREGISTERED` scoate tokenul din `push.json`; fara `push` in cerere nu se trimite nimic;
  - plafoane: 500 de randuri in fir si in actiuni (cad intai cele terminate; actiunile in asteptare nu cad),
    20 de tokenuri.
v1.1 (clasele `RefTintaAlegere`, `MesajAsistentV11`, `RaspunsLaIntrebare`, `Prezenta`):
  - `ref`, `tinta`, `alegere` pe mesajul lui Ion: validare strict, `mod: raspuns` doar la `decizie`, `alegere` doar
    cu `raspuns_la`, se intorc in `fir/noi` si in GET;
  - `intrebare`/`asteapta` cer 1-4 `optiuni` (id <= 40, eticheta <= 60, id-uri unice), alte tipuri nu le primesc;
    `masina` si `ref` pe mesajul asistentului;
  - raspunsul la o intrebare: 404 / 409 (nu e intrebare, deja raspuns) / 400 (optiune straina); `raspuns` pe
    intrebare si mesajul lui Ion apar impreuna (un singur `fir.jsonl`), niciodata una fara cealalta;
  - prezenta: PUT cu token de masina (dispozitiv 403, masina necunoscuta 404, corp strict), `masini` in GET cu
    pragurile de 180 s si 900 s la limita (ceas inlocuit), ordine fixa, nicio raportare = offline cu `ultima: null`.
v1.2 (clasa `Detalii`):
  - `detalii` pe mesajul asistentului (POST) si `PUT/GET /api/asistent/fir/<id>/detalii`: 1-65 536 de caractere dupa strip,
    fara surogate, `null` = lipsa / sterge; 404 / 409 / 403 / 401; id-ul nu poate iesi din `detalii/`;
  - fisierul `detalii/<id>.md` (atomic, nu intra in `fir.jsonl`) cade cu mesajul la plafonul de 500, iar cursa dintre
    PUT si scrierea firului nu lasa fisier orfan; `are_detalii` pe fiecare mesaj, false pe cele vechi.
v1.3 (clasa `Live`):
  - `PUT /api/asistent/fir/<id>/live` (token de masina; dispozitiv 403, fara token 401, sesiune cu CSRF): doar pe un mesaj al lui
    Ion (404 altfel, 400 la id invalid), corp strict (`text` 0-65 536 dupa strip, `unealta` <= 80 sau null, `gata` bool), `seq`
    creste cu 1, 409 dupa `gata`, fisierul `live/<id>.json` atomic; fiecare PUT matura fisierele de peste 15 minute;
  - `GET .../live`: 404 / 200 / 204 cu `?dupa=<seq>` (400 la valoare gresita), si cu dispozitivul sau sesiunea;
  - `GET .../live/flux` (SSE): antete, `retry`, un eveniment pe seq nou, inchidere la `gata`, ping la 15 s, plafon 60 s,
    `gol` dupa 20 s fara fisier, `Last-Event-ID`, 204 la reconectare dupa `gata`; ceasul e de proba, nimic nu asteapta.
v1.5 (clasa `EditareV15`):
  - `PUT /api/asistent/fir/<id>` {text, titlu?}: doar mesajul `lucreaza` al asistentului (409 la alt tip si la mesajul lui Ion), token de
    masina sau sesiune (dispozitiv 403, fara token 401), text 1-2000 dupa strip, `titlu` <= 140 sau null (il sterge), alt camp 400 cu calea,
    404 la id invalid / necunoscut / scos la plafon; pune `actualizat`, nu atinge `ts`, nu trimite push, scrie sub blocarea firului;
    text identic = 200 fara rescrierea firului; `actualizat` pe fiecare mesaj din GET (null cat n-a fost editat).
v1.7 (clasa `PasiV17`, `OprireV17`, `AtasamenteV17`, `CapabilitatiV17`):
  - `pasi` (<= 30 de {unealta 1-80, eticheta 1-120}) si `durata_s` (0-86400) doar pe `raspuns|info|rezultat` ale asistentului, `[]`/null
    cand lipsesc, camp necunoscut in pas = 400; `POST/GET .../fir/<id>/oprire`: 202 idempotent pe `nou|preluat`, 409 pe `gata|eroare` si pe
    mesajul asistentului, 404, token (dispozitivul doar la POST, la GET 403), `oprire_ceruta` in GET si in `fir/noi`;
  - `POST /api/asistent/atasamente`: tipul dupa primii octeti, 10 MB, 20 pe ora, 600 pe disc, atomic, token de sesiune cu CSRF, de
    dispozitiv si de masina; `GET .../atasamente/<id>` cu antetele cerute si fara iesire din director; `atasamente` pe mesajul lui Ion;
  - `capabilitati` in GET.
v1.8 (clasa `VoceV18`):
  - `sursa: voce` pe mesajul obisnuit al lui Ion: `nou`, il preia conducatorul, intra in limita de 30 pe ora; pe mesajul asistentului
    din ruta masinii ramane camp necunoscut (400), ca `conversatie` si `n`;
  - `POST /api/asistent/fir/voce`: sesiune cu CSRF, dispozitiv si masina (fara token 401), corp strict (conversatie 1-80 din A-Za-z0-9_-,
    1-50 de randuri {n >= 0, cine ion|torq, text 1-2000 fara caractere de control}), `ion` -> mesaj `gata` cu `via` din token si
    `sursa: voce`, `torq` -> `raspuns` al asistentului fara push; `fir/noi` nu le intoarce; idempotent pe `(conversatie, n)`; ordinea
    dupa `n`; 300 de randuri pe ora (429 + Retry-After, nimic scris) separat de cele 30 ale lui Ion; `conversatie` si `n` in GET;
  - `voce` in `capabilitati`.
v1.10 (clasa `CarduriV110`):
  - `carduri` (1-5 de {id, titlu <= 80, text <= 400, propunere?: {actiune a-z0-9_-, descriere <= 200}}) doar pe mesajul `brief` al asistentului,
    id-uri unice, camp necunoscut = 400 cu calea, `[]` pe mesajele fara carduri, `carduri` in `capabilitati`;
  - `POST /api/asistent/fir/<id>/carduri/<card_id>` {raspuns: da|nu, motiv?}: pune `raspuns` pe card si, in aceeasi scriere, un mesaj `nou`
    al lui Ion cu `card {...}` si `raspuns_la` = brief (il preia conducatorul); dublu-tap = 200 `repetat` fara scriere, alt raspuns = 409,
    card fara propunere = 409, necunoscut = 404, motiv doar la `nu`; nu intra in cele 30 de mesaje pe ora; sesiune, dispozitiv, masina.
v1.20 (clasa `RefVaultV120`):
  - `ref.tip: vault`: `id` = calea unei note sau a unui fisier din vault (pana la 400 de caractere), validata cu functiile cititorului si cu
    excluderile identitatii care trimite; cale cu `..`, exclusa pentru dispozitiv, inexistenta sau vault neconfigurat = 400 cu acelasi mesaj;
    `pagina` (1-100000) doar la `vault`; `ref_tipuri` il anunta; `fir/noi` si GET il dau neschimbat.
v1.25 (clasa `UrmeV125`):
  - `GET /api/asistent/urme?tip&id[&titlu][&limita]`: intrebarile lui Ion cu acel `ref` (si `titlu` exact, ca sa se deosebeasca stirile editiei), cele
    mai noi intai, `total` pe tot firul, `limita` 1-20 (implicit 5), cu primele 300 de caractere din ultimul `raspuns`/`rezultat` al lui Torq,
    `lucreaza` cat intrebarea e in lucru; 400 la tip/id/titlu/limita gresite, 401 fara token, dispozitivul si masina trec; `urme` in `capabilitati`.
Directorul datelor e unul temporar: un test nu scrie niciodata in `uploads/` din proiect. Nicio proba nu atinge
reteaua: `fcm.trimite_date` sau `fcm._http_post` sunt inlocuite.
"""

import hashlib
import io
import json
import os
import shutil
import signal
import stat
import queue
import sqlite3
import subprocess
import tempfile
import threading
import time
import unittest
import zipfile
from datetime import datetime, timedelta, timezone
from unittest import mock

from _aplicatia import DEVICE, FULL, CuAplicatia
from blueprints import asistent, asistent_fir, asistent_loc, fcm
from test_vault_cititor import reseteaza_lista, scrie as scrie_in_vault, vault_de_proba

ACUM = datetime(2026, 11, 22, 8, 0, 0, tzinfo=timezone.utc)
REV0 = int(ACUM.timestamp() * 1000)               # v1.9: primul `rev` scris cu ceasul fixat la ACUM
TOKEN_FCM = 'fcm-token-' + 'a' * 60
APLICATIE = 'org.iupif.torqa'
OPENSSL = shutil.which('openssl')
TRIMITE_REAL = fcm.trimite_date
unittest_skip_openssl = unittest.skipUnless(OPENSSL, 'openssl lipseste: nu se poate genera o cheie de proba')


def item(id_='torqa:task-9', **camp):
    base = {'id': id_, 'sursa': 'torqa', 'titlu': 'Task restant ' + id_, 'de_ce': 'Termen depasit cu 3 zile.',
            'gravitate': 'urgent', 'termen': '2026-11-19', 'prima_data': '2026-11-19T06:00:00Z', 'stare': 'nou',
            'amanat_pana': None, 'incredere': 'proprie', 'actiuni': ['gata', 'amana', 'ignora', 'claude']}
    base.update(camp)
    return base


def registru(*items, generat='2026-11-22T07:35:00Z', **camp):
    r = {'v': 1, 'generat': generat, 'items': list(items),
         'surse': {'torqa': {'ok': True}, 'mail': {'ok': False, 'eroare': 'Outlook nu raspunde'}},
         'veghe': {'generat': '2026-11-22T07:30:00Z', 'total': 46, 'ok': 45,
                   'picate': [{'nume': 'backup-vault', 'detaliu': 'ultima rulare acum 3 zile'}]}}
    r.update(camp)
    return r


class Baza(CuAplicatia):

    def setUp(self):
        super().setUp()
        self.dir = os.path.join(self.dir_temp(), 'asistent')
        self.patch(asistent, 'DIR_ASISTENT', self.dir)
        with asistent_fir.scrie(0, stampileaza=False, taie=False) as t:      # baza e a clasei, nu a testului: firul pleaca gol
            t.conn.execute('DELETE FROM asistent_fir')
        self.acum = ACUM
        self.patch(asistent, '_acum', lambda: self.acum)
        self.env = mock.patch.dict(os.environ)
        self.env.start()
        self.addCleanup(self.env.stop)
        os.environ.pop('FCM_SERVICE_ACCOUNT_FILE', None)
        os.environ['ASISTENT_LINISTE'] = ''                          # orele de liniste au testul lor; aici ora nu conteaza
        self.patch(self.app_module, 'RATE_LIMIT', 100000)           # limita de 60/min per IP nu e subiectul acestor teste
        fcm._CONT.update(cale=None, mtime=None, val=None)

    def tearDown(self):
        # Firul de push al procesului ramane intre teste: un mesaj ramas in coada s-ar trimite dupa ce
        # mock-urile testului au fost scoase.
        self.assertTrue(asistent.asteapta_push(5), 'coada de push nu s-a golit')
        super().tearDown()

    def h(self, token=FULL):
        return self.bearer(token) if token else {}

    def pune(self, cuprins, token=FULL):
        return self.client.put('/api/asistent/registru', json=cuprins, headers=self.h(token))

    def pune_ok(self, *items, **camp):
        r = self.pune(registru(*items, **camp))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def vedere(self, token=DEVICE):
        r = self.client.get('/api/asistent', headers=self.h(token))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def lista_dir(self):
        """Fisierele din directorul asistentului (gol cand nu s-a scris nimic: firul nu mai creeaza directorul)."""
        return sorted(os.listdir(self.dir)) if os.path.isdir(self.dir) else []

    def baza_pica(self, eroare=None):
        """Orice acces la baza firului da eroare (baza blocata, fisier care nu se poate deschide)."""
        return mock.patch.object(asistent_fir, 'conexiune', side_effect=eroare or sqlite3.OperationalError('unable to open database file'))

    def comit_pica(self):
        """Tranzactia de scriere pica la sfarsit (disc plin la COMMIT): nimic din ea nu ramane."""
        return mock.patch.object(asistent_fir.Tranzactie, 'inchide', side_effect=sqlite3.OperationalError('database or disk is full'))

    def fisier(self, nume):
        """Continutul unui fisier al asistentului. `fir.jsonl` nu mai exista (v49): firul din tabela, in formatul vechi (export)."""
        if nume == 'fir.jsonl':
            with asistent_fir.citire() as conn:
                return asistent_fir.export_jsonl(conn)
        with open(os.path.join(self.dir, nume), 'rb') as fh:
            return fh.read()

    def randuri(self, nume):
        if nume == 'fir.jsonl':
            with asistent_fir.citire() as conn:
                return asistent_fir.toate(conn)
        return [json.loads(l) for l in self.fisier(nume).decode('utf-8').split('\n') if l.strip()]

    def scrie_randuri(self, nume, randuri):
        if nume == 'fir.jsonl':
            # Randurile se pun cum sunt (cu sau fara `rev`), fara stampila si fara plafon: un fir de dinaintea v1.9 sau unul peste 500.
            with asistent_fir.scrie(0, stampileaza=False, taie=False) as t:
                t.conn.execute('DELETE FROM asistent_fir')
                for r in randuri:
                    t.adauga(r)
            return
        os.makedirs(self.dir, exist_ok=True)
        with open(os.path.join(self.dir, nume), 'w', encoding='utf-8') as fh:
            for r in randuri:
                fh.write(json.dumps(r) + '\n')

    def actiune(self, item_id='torqa:task-9', actiune='gata', token=DEVICE, **camp):
        return self.client.post('/api/asistent/actiune', json={'item_id': item_id, 'actiune': actiune, **camp},
                                headers=self.h(token))

    def actiuni(self, token=FULL, stare=None):
        return self.client.get('/api/asistent/actiuni', headers=self.h(token),
                               query_string={'stare': stare} if stare else None)

    def consuma(self, uid, token=FULL, **corp):
        return self.client.post('/api/asistent/actiuni/%s/consumat' % uid, json=corp or {'rezultat': 'ok'},
                                headers=self.h(token))

    def scrie_ion(self, text='Fa-mi un rezumat', token=DEVICE, **camp):
        return self.client.post('/api/asistent/fir', json={'text': text, **camp}, headers=self.h(token))

    def scrie_asistent(self, token=FULL, **camp):
        corp = {'cine': 'asistent', 'tip': 'info', 'text': 'Salut'}
        corp.update(camp)
        return self.client.post('/api/asistent/fir', json=corp, headers=self.h(token))

    def noi(self, token=FULL):
        r = self.client.get('/api/asistent/fir/noi', headers=self.h(token))
        self.assertEqual(r.status_code, 200)
        return r.get_json()

    def stare(self, id_, stare, token=FULL, **camp):
        return self.client.post('/api/asistent/fir/%s/stare' % id_, json={'stare': stare, **camp}, headers=self.h(token))

    def token_push(self, token=TOKEN_FCM, auth=DEVICE, **camp):
        corp = {'token': token, 'platforma': 'android', 'aplicatie': APLICATIE, 'versiune': '1.0.0'}
        corp.update(camp)
        return self.client.post('/api/asistent/push/token', json=corp, headers=self.h(auth))

    def tokenuri(self):
        return json.loads(self.fisier('push.json'))['tokeni']

    def push_gata(self):
        """Asteapta firul de fundal si intoarce blocul `push` din GET (v1.9: trimiterea nu mai e in cerere)."""
        self.assertTrue(asistent.asteapta_push(5), 'coada de push nu s-a golit')
        return self.vedere()['push']


# --------------------------------------------------------------------------- registrul

class Registru(Baza):

    def test_put_valid_scrie_si_raspunde(self):
        r = self.pune(registru(item('a:1'), item('a:2', stare='gata')))
        self.assertEqual((r.status_code, r.get_json()), (200, {'ok': True, 'items': 2}))
        self.assertEqual(sorted(os.listdir(self.dir)), ['asistent.lock', 'registru.json'], 'niciun .tmp ramas')
        stocat = json.loads(self.fisier('registru.json'))
        self.assertEqual(stocat['generat'], '2026-11-22T07:35:00Z')
        self.assertEqual(stocat['items'][0]['link'], None, 'campurile optionale lipsa se completeaza cu null')

    def test_sursa_erori_a_erorilor_din_torqa_e_acceptata(self):
        r = self.pune(registru(item('erori:torqa', sursa='erori')))
        self.assertEqual((r.status_code, r.get_json()), (200, {'ok': True, 'items': 1}))

    def test_registru_gol_de_itemi_e_valid(self):
        r = self.pune(registru(surse={}, veghe=None))
        self.assertEqual(r.get_json(), {'ok': True, 'items': 0})

    def test_aceeasi_cerere_de_doua_ori_lasa_acelasi_fisier(self):
        c = registru(item())
        self.pune(c)
        prima = self.fisier('registru.json')
        self.assertEqual(self.pune(c).status_code, 200)
        self.assertEqual(self.fisier('registru.json'), prima)

    def test_generat_mai_vechi_da_409_si_nu_scrie(self):
        self.pune_ok(item())
        prima = self.fisier('registru.json')
        r = self.pune(registru(item('a:alt'), generat='2026-11-22T07:00:00Z'))
        self.assertEqual(r.status_code, 409)
        self.assertIn('2026-11-22T07:35:00Z', r.get_json()['error'])
        self.assertEqual(self.fisier('registru.json'), prima)
        self.assertEqual(self.pune(registru(item('a:alt'), generat='2026-11-22T07:36:00Z')).status_code, 200)

    def test_fus_orar_in_generat_se_compara_ca_moment(self):
        self.pune_ok(item(), generat='2026-11-22T09:00:00+02:00')              # = 07:00Z
        self.assertEqual(self.pune(registru(item(), generat='2026-11-22T06:59:00Z')).status_code, 409)

    BAD = (
        ('camp necunoscut sus', lambda r: r.update(extra=1), 'corpul.extra'),
        ('v gresit', lambda r: r.update(v=2), 'v:'),
        ('v bool', lambda r: r.update(v=True), 'v:'),
        ('generat fara fus', lambda r: r.update(generat='2026-11-22T07:35:00'), 'generat'),
        ('generat luna 13', lambda r: r.update(generat='2026-13-22T07:35:00Z'), 'generat'),
        ('generat lipsa', lambda r: r.pop('generat'), 'generat'),
        ('items nu e lista', lambda r: r.update(items={}), 'corpul.items'),
        ('items peste 300', lambda r: r.update(items=[item('a:%d' % i) for i in range(301)]), 'corpul.items'),
        ('item nu e obiect', lambda r: r.update(items=['x']), 'items[0]'),
        ('item camp necunoscut', lambda r: r['items'][0].update(nou=1), 'items[0].nou'),
        ('item id lipsa', lambda r: r['items'][0].pop('id'), 'items[0].id'),
        ('item id peste 120', lambda r: r['items'][0].update(id='x' * 121), 'items[0].id'),
        ('item id duplicat', lambda r: r['items'].append(item()), 'items[1].id'),
        ('sursa necunoscuta', lambda r: r['items'][0].update(sursa='whatsapp'), 'items[0].sursa'),
        ('titlu gol', lambda r: r['items'][0].update(titlu=' '), 'items[0].titlu'),
        ('titlu peste 140', lambda r: r['items'][0].update(titlu='t' * 141), 'items[0].titlu'),
        ('de_ce peste 200', lambda r: r['items'][0].update(de_ce='d' * 201), 'items[0].de_ce'),
        ('gravitate', lambda r: r['items'][0].update(gravitate='mare'), 'items[0].gravitate'),
        ('termen invalid', lambda r: r['items'][0].update(termen='2026-02-30'), 'items[0].termen'),
        ('termen cu ora', lambda r: r['items'][0].update(termen='2026-11-19T10:00:00Z'), 'items[0].termen'),
        ('prima_data invalida', lambda r: r['items'][0].update(prima_data='ieri'), 'items[0].prima_data'),
        ('stare necunoscuta', lambda r: r['items'][0].update(stare='sters'), 'items[0].stare'),
        ('amanat fara amanat_pana', lambda r: r['items'][0].update(stare='amanat', amanat_pana=None), 'items[0].amanat_pana'),
        ('incredere', lambda r: r['items'][0].update(incredere='poate'), 'items[0].incredere'),
        ('actiune necunoscuta', lambda r: r['items'][0].update(actiuni=['sterge']), 'items[0].actiuni[0]'),
        ('actiuni duplicate', lambda r: r['items'][0].update(actiuni=['gata', 'gata']), 'items[0].actiuni'),
        ('nu_util nu se declara', lambda r: r['items'][0].update(actiuni=['nu_util']), 'items[0].actiuni[0]'),
        ('link absolut', lambda r: r['items'][0].update(link='/etc/passwd'), 'items[0].link'),
        ('link cu ..', lambda r: r['items'][0].update(link='wiki/../../x.md'), 'items[0].link'),
        ('link javascript', lambda r: r['items'][0].update(link='javascript:alert(1)'), 'items[0].link'),
        ('link http', lambda r: r['items'][0].update(link='http://exemplu.ro/x'), 'items[0].link'),
        ('surse nu e obiect', lambda r: r.update(surse=[]), 'surse'),
        ('surse ok nu e bool', lambda r: r['surse']['torqa'].update(ok='da'), 'surse.torqa.ok'),
        ('surse camp necunoscut', lambda r: r['surse']['torqa'].update(x=1), 'surse.torqa.x'),
        ('surse eroare lunga', lambda r: r['surse']['mail'].update(eroare='e' * 201), 'surse.mail.eroare'),
        ('surse nume prost', lambda r: r['surse'].update({'Mail Server': {'ok': True}}), 'surse.Mail Server'),
        ('veghe camp necunoscut', lambda r: r['veghe'].update(x=1), 'veghe.x'),
        ('veghe ok peste total', lambda r: r['veghe'].update(ok=50), 'veghe.ok'),
        ('veghe total negativ', lambda r: r['veghe'].update(total=-1), 'veghe.total'),
        ('veghe picat fara nume', lambda r: r['veghe']['picate'][0].pop('nume'), 'veghe.picate[0].nume'),
        ('veghe detaliu lung', lambda r: r['veghe']['picate'][0].update(detaliu='d' * 201), 'veghe.picate[0].detaliu'),
        ('veghe categorii nu e obiect', lambda r: r['veghe'].update(categorii=[]), 'veghe.categorii'),
        ('veghe categorie necunoscuta', lambda r: r['veghe'].update(categorii={'ftp': {'total': 1, 'ok': 1}}),
         'veghe.categorii.ftp'),
        ('veghe categorie ok peste total', lambda r: r['veghe'].update(categorii={'http': {'total': 1, 'ok': 2}}),
         'veghe.categorii.http.ok'),
        ('veghe categorie camp necunoscut',
         lambda r: r['veghe'].update(categorii={'disc': {'total': 1, 'ok': 1, 'x': 0}}), 'veghe.categorii.disc.x'),
        ('veghe categorie fara total', lambda r: r['veghe'].update(categorii={'timer': {'ok': 1}}),
         'veghe.categorii.timer.total'),
    )

    def test_corp_invalid_da_400_cu_calea_campului_si_pastreaza_registrul(self):
        self.pune_ok(item('vechi:1'))
        prima = self.fisier('registru.json')
        for nume, strica, cale in self.BAD:
            with self.subTest(nume):
                r = registru(item())
                strica(r)
                raspuns = self.pune(r)
                self.assertEqual(raspuns.status_code, 400, raspuns.get_data(as_text=True))
                self.assertIn(cale, raspuns.get_json()['error'])
                self.assertEqual(self.fisier('registru.json'), prima)

    def test_json_invalid_si_corp_care_nu_e_obiect(self):
        for corp in (b'', b'{', b'[]', b'"x"', b'null'):
            with self.subTest(corp=corp):
                r = self.client.put('/api/asistent/registru', data=corp, headers=dict(self.h(), **{'Content-Type': 'application/json'}))
                self.assertEqual(r.status_code, 400)

    def test_corp_prea_mare_413(self):
        r = self.client.put('/api/asistent/registru', data=b' ' * (1024 * 1024 + 10),
                            headers=dict(self.h(), **{'Content-Type': 'application/json'}))
        self.assertEqual(r.status_code, 413)

    def test_300_de_itemi_trec(self):
        self.assertEqual(self.pune_ok(*[item('a:%d' % i) for i in range(300)])['items'], 300)

    def test_diacriticele_se_pastreaza(self):
        self.pune_ok(item(titlu='Verifică ștergerea în așteptare'))
        self.assertEqual(self.vedere()['registru']['items'][0]['titlu'], 'Verifică ștergerea în așteptare')

    def test_link_valid_relativ_si_https(self):
        for link in ('wiki/job/Foo bar.md', 'https://pif.iupif.org/torqa/'):
            with self.subTest(link=link):
                self.assertEqual(self.pune(registru(item(link=link), generat='2026-11-22T07:40:00Z')).status_code, 200)

    def test_registrul_stricat_pe_disc_nu_strica_get(self):
        os.makedirs(self.dir)
        with open(os.path.join(self.dir, 'registru.json'), 'w') as fh:
            fh.write('{"v": 1')
        v = self.vedere()
        self.assertEqual((v['registru']['generat'], v['registru']['items']), (None, []))


# --------------------------------------------------------------------------- GET /api/asistent

class Vedere(Baza):

    def test_fara_registru_totul_e_gol(self):
        v = self.vedere()
        self.assertEqual(v, {'v': 1, 'acum': '2026-11-22T08:00:00Z',
                             'ref_tipuri': ['item', 'decizie', 'verificare', 'job', 'istoric', 'task', 'proiect', 'vault', 'stiri', 'stiri-articol'],
                             'capabilitati': ['ref-task', 'pasi', 'oprire', 'atasamente', 'voce', 'delta', 'evenimente', 'carduri', 'resurse', 'calculator', 'fisiere', 'loc', 'setari', 'pasi-lucru', 'surse', 'urme', 'propuneri', 'inlocuire', 'actiuni-linie', 'actiune-propusa'],
                             'fir_rev': 0, 'fir_delta': False,
                             'registru': {'generat': None, 'vechime_min': None, 'items': [], 'surse': {}},
                             'veghe': None, 'fir': [], 'actiuni_in_asteptare': [], 'push': {'configurat': False, 'ultimele': [], 'erori': []},
                             'masini': [{'id': i, 'nume': n, 'stare': 'offline', 'ultima': None, 'idle_min': None}
                                        for i, n in (('server', 'Server'), ('pc-job', 'PC job'), ('ionpc', 'IONPC'))]})

    def test_registru_vechime_surse_si_veghe(self):
        self.pune_ok(item())
        v = self.vedere()
        self.assertEqual(v['registru']['generat'], '2026-11-22T07:35:00Z')
        self.assertEqual(v['registru']['vechime_min'], 25)
        self.assertEqual(v['registru']['surse']['mail'], {'ok': False, 'eroare': 'Outlook nu raspunde'})
        self.assertEqual(v['veghe']['total'], 46)
        self.assertEqual(v['veghe']['picate'][0]['nume'], 'backup-vault')
        self.assertNotIn('categorii', v['veghe'])

    def test_veghe_categorii_optionale_trec_in_vedere(self):
        cat = {'http': {'total': 9, 'ok': 9}, 'timer': {'total': 23, 'ok': 22}, 'docker': {'total': 10, 'ok': 10},
               'putere': {'total': 2, 'ok': 2}, 'disc': {'total': 1, 'ok': 1}, 'netdata': {'total': 1, 'ok': 1}}
        r = registru(item())
        r['veghe']['categorii'] = cat
        self.assertEqual(self.pune(r).status_code, 200)
        self.assertEqual(self.vedere()['veghe']['categorii'], cat)

    def test_filtrarea_itemilor_active(self):
        trecut, viitor = '2026-11-22T07:59:59Z', '2026-11-22T08:00:01Z'
        self.pune_ok(
            item('a:nou', stare='nou'), item('a:vazut', stare='vazut'),
            item('a:amanat-expirat', stare='amanat', amanat_pana=trecut),
            item('a:amanat-acum', stare='amanat', amanat_pana='2026-11-22T08:00:00Z'),
            item('a:amanat-viitor', stare='amanat', amanat_pana=viitor),
            item('a:gata', stare='gata'), item('a:ignorat', stare='ignorat'), item('a:claude', stare='la_claude'))
        ids = [it['id'] for it in self.vedere()['registru']['items']]
        self.assertEqual(ids, ['a:nou', 'a:vazut', 'a:amanat-expirat', 'a:amanat-acum'])

    def test_amanat_cu_fus_orar_se_compara_ca_moment(self):
        self.pune_ok(item('a:1', stare='amanat', amanat_pana='2026-11-22T10:00:00+02:00'),   # = 08:00Z
                     item('a:2', stare='amanat', amanat_pana='2026-11-22T10:30:00+02:00'))   # = 08:30Z
        self.assertEqual([it['id'] for it in self.vedere()['registru']['items']], ['a:1'])

    def test_fir_ultimele_100_cele_mai_vechi_intai(self):
        self.scrie_randuri('fir.jsonl', [{'id': 'm_%06x' % i, 'ts': '2026-11-22T07:00:00Z', 'cine': 'asistent',
                                          'tip': 'info', 'text': 'mesaj %d' % i} for i in range(130)])
        fir = self.vedere()['fir']
        self.assertEqual((len(fir), fir[0]['text'], fir[-1]['text']), (100, 'mesaj 30', 'mesaj 129'))
        self.assertEqual(set(fir[0]), {'id', 'ts', 'cine', 'tip', 'titlu', 'text', 'sursa', 'item_id', 'task_id',
                                        'link', 'butoane', 'raspuns_la', 'stare', 'stare_detaliu', 'via',
                                        'ref', 'tinta', 'alegere', 'optiuni', 'masina', 'raspuns', 'carduri', 'card', 'surse', 'are_detalii', 'sugestii', 'actualizat',
                                    'pasi', 'durata_s', 'oprire_ceruta', 'atasamente', 'fisiere', 'conversatie', 'n', 'rev', 'loc', 'inlocuit_de',
                                    'clasa', 'cheie', 'repetari'})      # v1.21: alerta|info|rezultat poarta clasa (test_clase_randuri.py)
        self.assertEqual(fir[0]['butoane'], [])

    def test_sesiunea_si_tokenul_de_masina_citesc_la_fel(self):
        self.pune_ok(item())
        self.assertEqual(self.vedere(FULL), self.vedere(DEVICE))
        self.login()
        r = self.client.get('/api/asistent')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.get_json()['registru']['items']), 1)

    def test_push_configurat_dupa_fisierul_de_cont(self):
        self.assertFalse(self.vedere()['push']['configurat'])
        with mock.patch.object(fcm, 'configurat', return_value=True):
            self.assertTrue(self.vedere()['push']['configurat'])


# --------------------------------------------------------------------------- acces

class Acces(Baza):

    RUTE_MASINA = (
        ('put', '/api/asistent/registru'), ('get', '/api/asistent/actiuni'),
        ('post', '/api/asistent/actiuni/0123456789ab/consumat'), ('get', '/api/asistent/fir/noi'),
        ('post', '/api/asistent/fir/m_ab12cd/stare'), ('put', '/api/asistent/fir/m_ab12cd/detalii'),
        ('put', '/api/asistent/fir/m_ab12cd/live'),
    )

    def test_dispozitivul_primeste_403_pe_rutele_asistentului(self):
        for metoda, cale in self.RUTE_MASINA:
            with self.subTest(cale=cale):
                r = getattr(self.client, metoda)(cale, json=registru() if metoda == 'put' else {}, headers=self.h(DEVICE))
                self.assertEqual(r.status_code, 403)
                self.assertIn('dispozitiv', r.get_json()['error'])

    def test_dispozitivul_nu_scrie_ca_asistent(self):
        r = self.scrie_asistent(token=DEVICE)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.client.get('/api/asistent', headers=self.h(DEVICE)).get_json()['fir'], [])

    def test_fara_autentificare_401_pe_toate(self):
        for metoda, cale in self.RUTE_MASINA + (('get', '/api/asistent'), ('post', '/api/asistent/actiune'),
                                                 ('post', '/api/asistent/fir'), ('post', '/api/asistent/push/token'),
                                                 ('get', '/api/asistent/fir/m_ab12cd/detalii'),
                                                 ('get', '/api/asistent/fir/m_ab12cd/live'),
                                                 ('get', '/api/asistent/fir/m_ab12cd/live/flux'),
                                                 ('delete', '/api/asistent/push/token')):
            with self.subTest(cale=cale, metoda=metoda):
                self.assertEqual(self.client.open(cale, method=metoda.upper(), json={}).status_code, 401)

    def test_token_gresit_401(self):
        self.assertEqual(self.client.get('/api/asistent', headers=self.h('gresit')).status_code, 401)

    def test_dispozitivul_trece_pe_rutele_torqa(self):
        self.pune_ok(item())
        self.assertEqual(self.client.get('/api/asistent', headers=self.h(DEVICE)).status_code, 200)
        self.assertEqual(self.actiune(token=DEVICE).status_code, 201)
        self.assertEqual(self.scrie_ion(token=DEVICE).status_code, 201)
        self.assertEqual(self.token_push(auth=DEVICE).status_code, 200)

    def test_sesiunea_scrie_ca_ion_cu_csrf(self):
        self.login()
        self.client.get('/api/asistent')
        csrf = {'X-CSRF-Token': self.client.get_cookie('csrf_token').value}
        r = self.client.post('/api/asistent/fir', json={'text': 'din browser'}, headers=csrf)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        r = self.client.post('/api/asistent/fir', json={'cine': 'asistent', 'tip': 'info', 'text': 'x'}, headers=csrf)
        self.assertEqual(r.status_code, 403)
        self.assertEqual([m['cine'] for m in self.vedere()['fir']], ['ion'])


# --------------------------------------------------------------------------- actiuni

class Actiuni(Baza):

    def setUp(self):
        super().setUp()
        self.pune_ok(item(), item('mail:5', actiuni=['gata']), item('vault:2', actiuni=[]))

    def test_din_torq_doar_de_la_masina(self):
        """Torq decide singur un item (din=torq): masina poate, telefonul nu (decizia lui Ion n-ar trebui sa para a lui Torq)."""
        r = self.actiune('torqa:task-9', 'gata', token=FULL, din='torq')
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual(self.actiuni().get_json()[0]['din'], 'torq')
        r = self.actiune('mail:5', 'gata', token=DEVICE, din='torq')
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
        self.assertIn('torq vine doar de la masina', r.get_json()['error'])

    def test_ciclul_asteapta_consumat(self):
        r = self.actiune('torqa:task-9', 'claude', din='notificare')
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        uid = r.get_json()['uid']
        self.assertEqual(list(r.get_json()), ['uid'])
        self.assertRegex(uid, r'^[0-9a-f]{12}$')
        self.assertEqual([a['uid'] for a in self.actiuni(stare='asteapta').get_json()], [uid])
        self.assertEqual(self.vedere()['actiuni_in_asteptare'],
                         [{'uid': uid, 'item_id': 'torqa:task-9', 'actiune': 'claude'}])
        a = self.actiuni().get_json()[0]
        self.assertEqual(a, {'uid': uid, 'ts': '2026-11-22T08:00:00Z', 'item_id': 'torqa:task-9',
                             'actiune': 'claude', 'zile': None, 'din': 'notificare'})
        r = self.consuma(uid, rezultat='ok', mesaj='dat lui Claude')
        self.assertEqual((r.status_code, r.get_json()), (200, {'ok': True, 'uid': uid}))
        self.assertEqual(self.actiuni(stare='asteapta').get_json(), [])
        self.assertEqual(self.vedere()['actiuni_in_asteptare'], [])
        consumata = self.actiuni(stare='consumat').get_json()
        self.assertEqual([x['uid'] for x in consumata], [uid])
        rand = self.randuri('actiuni.jsonl')[0]
        self.assertEqual((rand['stare'], rand['rezultat'], rand['mesaj'], rand['consumat']),
                         ('consumat', 'ok', 'dat lui Claude', '2026-11-22T08:00:00Z'))

    def test_dupa_consum_itemul_poate_primi_alta_actiune(self):
        uid = self.actiune().get_json()['uid']
        self.assertEqual(self.actiune(actiune='ignora').status_code, 409)
        self.consuma(uid, rezultat='fail')
        self.assertEqual(self.actiune(actiune='ignora').status_code, 201)

    def test_a_doua_actiune_pe_acelasi_item_cat_prima_asteapta_409(self):
        self.assertEqual(self.actiune().status_code, 201)
        r = self.actiune(actiune='claude')
        self.assertEqual(r.status_code, 409)
        self.assertEqual(len(self.randuri('actiuni.jsonl')), 1)
        self.assertEqual(self.actiune('mail:5').status_code, 201, 'alt item: nicio problema')

    def test_item_necunoscut_404_si_fara_registru_404(self):
        self.assertEqual(self.actiune('nu:exista').status_code, 404)
        shutil.rmtree(self.dir)
        self.assertEqual(self.actiune().status_code, 404)

    def test_actiunea_trebuie_sa_fie_a_itemului(self):
        self.assertEqual(self.actiune('mail:5', 'claude').status_code, 400)
        r = self.actiune('mail:5', 'amana')
        self.assertEqual(r.status_code, 400)
        self.assertIn('corpul.actiune', r.get_json()['error'])
        self.assertEqual(self.actiune('mail:5', 'gata').status_code, 201)

    def test_nu_util_e_mereu_permis(self):
        self.assertEqual(self.actiune('vault:2', 'nu_util').status_code, 201)
        self.assertEqual(self.actiune('vault:2', 'gata').status_code, 400, 'itemul n-are `gata`')
        self.assertEqual(self.actiune('vault:2', 'nu_util').status_code, 409, 'prima asteapta inca')

    def test_zile_la_amana(self):
        r = self.actiune(actiune='amana', zile=3)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(self.actiuni().get_json()[0]['zile'], 3)

    def test_amana_fara_zile_inseamna_o_zi(self):
        self.actiune(actiune='amana')
        self.assertEqual(self.actiuni().get_json()[0]['zile'], 1)

    def test_validarea_corpului(self):
        for corp, cale in (({}, 'corpul.item_id'),
                           ({'item_id': 'torqa:task-9'}, 'corpul.actiune'),
                           ({'item_id': 'torqa:task-9', 'actiune': 'sterge'}, 'corpul.actiune'),
                           ({'item_id': 'torqa:task-9', 'actiune': 'amana', 'zile': 0}, 'corpul.zile'),
                           ({'item_id': 'torqa:task-9', 'actiune': 'amana', 'zile': 32}, 'corpul.zile'),
                           ({'item_id': 'torqa:task-9', 'actiune': 'amana', 'zile': '2'}, 'corpul.zile'),
                           ({'item_id': 'torqa:task-9', 'actiune': 'amana', 'zile': True}, 'corpul.zile'),
                           ({'item_id': 'torqa:task-9', 'actiune': 'gata', 'zile': 2}, 'corpul.zile'),
                           ({'item_id': 'torqa:task-9', 'actiune': 'gata', 'din': 'sms'}, 'corpul.din'),
                           ({'item_id': 'torqa:task-9', 'actiune': 'gata', 'extra': 1}, 'corpul.extra'),
                           ({'item_id': 5, 'actiune': 'gata'}, 'corpul.item_id'),
                           ({'item_id': 'x' * 121, 'actiune': 'gata'}, 'corpul.item_id')):
            with self.subTest(corp=corp):
                r = self.client.post('/api/asistent/actiune', json=corp, headers=self.h(DEVICE))
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn(cale, r.get_json()['error'])
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'actiuni.jsonl')))

    def test_zile_31_trece(self):
        self.assertEqual(self.actiune(actiune='amana', zile=31).status_code, 201)

    def test_get_actiuni_cele_mai_vechi_intai_si_stare_invalida_400(self):
        self.actiune('mail:5', 'gata')
        self.acum = ACUM - timedelta(minutes=5)
        self.actiune('torqa:task-9', 'gata')
        self.assertEqual([a['item_id'] for a in self.actiuni().get_json()], ['torqa:task-9', 'mail:5'])
        self.assertEqual(self.actiuni(stare='toate').status_code, 400)

    def test_consum_validare_404_409(self):
        uid = self.actiune().get_json()['uid']
        for corp, cale in (({}, 'corpul.rezultat'), ({'rezultat': 'poate'}, 'corpul.rezultat'),
                           ({'rezultat': 'ok', 'mesaj': 'm' * 301}, 'corpul.mesaj'),
                           ({'rezultat': 'ok', 'x': 1}, 'corpul.x'), ({'rezultat': 'ok', 'mesaj': 5}, 'corpul.mesaj')):
            with self.subTest(corp=corp):
                r = self.client.post('/api/asistent/actiuni/%s/consumat' % uid, json=corp, headers=self.h())
                self.assertEqual(r.status_code, 400)
                self.assertIn(cale, r.get_json()['error'])
        self.assertEqual(self.consuma('0123456789ab').status_code, 404)
        self.assertEqual(self.consuma('nu-e-uid').status_code, 404)
        self.assertEqual(self.consuma(uid, rezultat='ok').status_code, 200)
        r = self.consuma(uid, rezultat='fail')
        self.assertEqual(r.status_code, 409)
        self.assertEqual(self.randuri('actiuni.jsonl')[0]['rezultat'], 'ok', 'o retrimitere nu rescrie rezultatul')

    def test_plafon_500_cad_cele_consumate_nu_cele_in_asteptare(self):
        vechi = [{'uid': '%012x' % i, 'ts': '2026-11-21T00:00:00Z', 'item_id': 'x:%d' % i, 'actiune': 'gata',
                  'zile': None, 'din': 'pagina', 'stare': 'consumat'} for i in range(499)]
        asteapta = {'uid': 'a' * 12, 'ts': '2026-11-21T00:00:00Z', 'item_id': 'mail:5', 'actiune': 'gata',
                    'zile': None, 'din': 'pagina', 'stare': 'asteapta'}
        self.scrie_randuri('actiuni.jsonl', [asteapta] + vechi + [dict(vechi[0], uid='b' * 12, stare='consumat')])
        self.assertEqual(self.actiune().status_code, 201)
        randuri = self.randuri('actiuni.jsonl')
        self.assertEqual(len(randuri), 500)
        self.assertEqual(randuri[0]['uid'], 'a' * 12, 'cea in asteptare nu cade')
        self.assertEqual(randuri[-1]['item_id'], 'torqa:task-9')
        self.assertNotIn('%012x' % 0, [r['uid'] for r in randuri], 'cea mai veche consumata a cazut')

    def test_rand_stricat_in_fisier_se_ignora(self):
        os.makedirs(self.dir, exist_ok=True)
        with open(os.path.join(self.dir, 'actiuni.jsonl'), 'w') as fh:
            fh.write('nu e json\n[1]\n')
        self.assertEqual(self.actiuni().get_json(), [])
        self.assertEqual(self.actiune().status_code, 201)


# --------------------------------------------------------------------------- fir

class Fir(Baza):

    def test_mesajul_lui_ion_intra_nou(self):
        r = self.scrie_ion('Ce am azi?', sursa='dictat')
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual(list(r.get_json()), ['id'])
        id_ = r.get_json()['id']
        self.assertRegex(id_, r'^m_[0-9a-f]{6}$')
        m = self.noi()[0]
        self.assertEqual(m, {'id': id_, 'ts': '2026-11-22T08:00:00Z', 'cine': 'ion', 'tip': 'mesaj', 'titlu': None,
                             'text': 'Ce am azi?', 'sursa': 'dictat', 'item_id': None, 'task_id': None, 'link': None,
                             'butoane': [], 'raspuns_la': None, 'stare': 'nou', 'stare_detaliu': None,
                             'via': 'dispozitiv', 'ref': None, 'tinta': 'auto', 'alegere': None, 'optiuni': [],
                             'masina': None, 'raspuns': None, 'carduri': [], 'card': None, 'surse': [], 'are_detalii': False, 'inlocuit_de': None, 'sugestii': [],
                             'actualizat': None, 'pasi': [], 'durata_s': None, 'oprire_ceruta': None, 'atasamente': [], 'fisiere': [],
                             'conversatie': None, 'n': None, 'rev': REV0 + 1, 'loc': 'chat'})

    def test_sursa_implicita_scris_si_cine_ion_acceptat(self):
        self.scrie_ion(cine='ion')
        self.assertEqual(self.noi()[0]['sursa'], 'scris')

    def test_cine_nu_se_poate_schimba_cu_dispozitivul(self):
        r = self.scrie_ion(cine='altcineva')
        self.assertEqual(r.status_code, 400)
        self.assertIn('corpul.cine', r.get_json()['error'])

    def test_validarea_mesajului_lui_ion(self):
        for corp, cale in (({}, 'corpul.text'), ({'text': ''}, 'corpul.text'), ({'text': '  \n '}, 'corpul.text'),
                           ({'text': 'x' * 2001}, 'corpul.text'), ({'text': 5}, 'corpul.text'),
                           ({'text': 'a\x00b'}, 'corpul.text'),
                           ({'text': 'x', 'sursa': 'vocal'}, 'corpul.sursa'),
                           ({'text': 'x', 'raspuns_la': 'abc'}, 'corpul.raspuns_la'),
                           ({'text': 'x', 'tip': 'alerta'}, 'corpul.tip'),
                           ({'text': 'x', 'stare': 'gata'}, 'corpul.stare')):
            with self.subTest(corp=corp):
                r = self.client.post('/api/asistent/fir', json=corp, headers=self.h(DEVICE))
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn(cale, r.get_json()['error'])
        self.assertEqual(self.randuri('fir.jsonl'), [])

    def test_2000_de_caractere_cu_rand_nou_si_diacritice_trec(self):
        self.assertEqual(self.scrie_ion('ă' * 1990 + '\nșț\n\tînț').status_code, 201)

    def test_corp_care_nu_e_obiect_400(self):
        for corp in ([], 'x', 5, None):
            r = self.client.post('/api/asistent/fir', json=corp, headers=self.h(DEVICE))
            self.assertEqual(r.status_code, 400, corp)

    def test_limita_de_30_pe_ora_31_da_429(self):
        for i in range(30):
            self.acum = ACUM + timedelta(seconds=i)
            self.assertEqual(self.scrie_ion('mesaj %d' % i).status_code, 201, i)
        self.acum = ACUM + timedelta(seconds=30)
        r = self.scrie_ion('al 31-lea')
        self.assertEqual(r.status_code, 429)
        self.assertEqual(r.headers['Retry-After'], '3571')                       # prima iese din fereastra la 08:00 + 1 h
        self.assertEqual(len(self.randuri('fir.jsonl')), 30)
        self.acum = ACUM + timedelta(hours=1, seconds=1)                           # a iesit prima
        self.assertEqual(self.scrie_ion('acum da').status_code, 201)             # in fereastra raman 28 + aceasta
        self.assertEqual(self.scrie_ion('inca unul').status_code, 201)           # a doua a iesit si ea (08:00:01)
        self.assertEqual(self.scrie_ion('peste').status_code, 429)

    def test_limita_nu_numara_mesajele_asistentului(self):
        for i in range(35):
            self.assertEqual(self.scrie_asistent(text='a %d' % i).status_code, 201)
        self.assertEqual(self.scrie_ion().status_code, 201)

    def test_ciclul_nou_preluat_gata(self):
        id_ = self.scrie_ion().get_json()['id']
        r = self.stare(id_, 'preluat')
        self.assertEqual((r.status_code, r.get_json()), (200, {'ok': True, 'id': id_, 'stare': 'preluat'}))
        self.assertEqual(self.noi(), [], 'preluat nu mai e nou')
        r = self.stare(id_, 'gata', task_id='T-77', mesaj='creat taskul')
        self.assertEqual(r.status_code, 200)
        m = next(m for m in self.vedere()['fir'] if m['id'] == id_)
        self.assertEqual((m['stare'], m['task_id'], m['stare_detaliu']), ('gata', 'T-77', 'creat taskul'))

    def test_tranzitiile_permise_si_interzise(self):
        permise = (('nou', 'preluat'), ('nou', 'gata'), ('nou', 'eroare'), ('preluat', 'gata'), ('preluat', 'eroare'))
        interzise = (('gata', 'preluat'), ('gata', 'eroare'), ('eroare', 'gata'), ('eroare', 'preluat'))
        for de_la, la in permise + interzise:
            with self.subTest(de_la=de_la, la=la):
                id_ = self.scrie_ion().get_json()['id']
                self.acum += timedelta(minutes=5)
                rand = next(r for r in self.randuri('fir.jsonl') if r['id'] == id_)
                if de_la != 'nou':
                    rand['stare'] = de_la
                    todos = [rand if r['id'] == id_ else r for r in self.randuri('fir.jsonl')]
                    self.scrie_randuri('fir.jsonl', todos)
                r = self.stare(id_, la)
                self.assertEqual(r.status_code, 200 if (de_la, la) in permise else 409, r.get_data(as_text=True))

    def test_aceeasi_stare_a_doua_oara_e_200_fara_rescriere(self):
        id_ = self.scrie_ion().get_json()['id']
        self.stare(id_, 'preluat', mesaj='prima')
        prima = self.fisier('fir.jsonl')
        r = self.stare(id_, 'preluat', mesaj='a doua')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.fisier('fir.jsonl'), prima)

    def test_stare_404_400_si_mesajul_asistentului_nu_are_stare(self):
        self.assertEqual(self.stare('m_ffffff', 'preluat').status_code, 404)
        self.assertEqual(self.stare('nu-e-id', 'preluat').status_code, 404)
        id_ = self.scrie_asistent().get_json()['id']
        self.assertEqual(self.stare(id_, 'preluat').status_code, 409)
        ion = self.scrie_ion().get_json()['id']
        for corp, cale in (({}, 'corpul.stare'), ({'stare': 'nou'}, 'corpul.stare'), ({'stare': 'dus'}, 'corpul.stare'),
                           ({'stare': 'gata', 'mesaj': 'm' * 301}, 'corpul.mesaj'),
                           ({'stare': 'gata', 'task_id': 7}, 'corpul.task_id'), ({'stare': 'gata', 'x': 1}, 'corpul.x')):
            with self.subTest(corp=corp):
                r = self.client.post('/api/asistent/fir/%s/stare' % ion, json=corp, headers=self.h())
                self.assertEqual(r.status_code, 400)
                self.assertIn(cale, r.get_json()['error'])

    def test_fir_noi_doar_ion_cu_stare_nou_cele_mai_vechi_intai(self):
        a = self.scrie_ion('primul').get_json()['id']
        self.acum += timedelta(minutes=1)
        self.scrie_asistent(text='raspuns')
        b = self.scrie_ion('al doilea').get_json()['id']
        self.acum += timedelta(minutes=1)
        c = self.scrie_ion('al treilea').get_json()['id']
        self.stare(b, 'preluat')
        self.assertEqual([m['id'] for m in self.noi()], [a, c])

    def test_asistentul_cu_cine_ion_scrie_mesaj_al_lui_ion(self):
        r = self.client.post('/api/asistent/fir', json={'cine': 'ion', 'text': 'prin masina'}, headers=self.h(FULL))
        self.assertEqual(r.status_code, 201)
        self.assertEqual(self.noi()[0]['text'], 'prin masina')

    def test_masina_fara_cine_e_mesajul_lui_ion(self):
        # Torqa cu tokenul de masina nu trimite `cine` (2026-11-22: „Fa” respins cu 400 de pe telefon).
        ref = {'tip': 'decizie', 'id': 'executor:A-021', 'titlu': 'Actualizeaza Sure', 'sursa': 'Do', 'masina': 'server',
               'mod': 'raspuns'}
        r = self.client.post('/api/asistent/fir', json={'text': 'Fa', 'ref': ref}, headers=self.h(FULL))
        self.assertEqual(r.status_code, 201)
        m = self.noi()[0]
        self.assertEqual((m['cine'], m['text'], m['ref']['id']), ('ion', 'Fa', 'executor:A-021'))

    def test_masina_fara_cine_nu_devine_mesaj_al_asistentului(self):
        r = self.client.post('/api/asistent/fir', json={'text': 'x', 'tip': 'info'}, headers=self.h(FULL))
        self.assertEqual(r.status_code, 400)
        self.assertIn('corpul.tip', r.get_json()['error'])
        r = self.client.post('/api/asistent/fir', json={'text': 'x', 'cine': 'altcineva'}, headers=self.h(FULL))
        self.assertEqual(r.status_code, 400)
        self.assertIn('corpul.cine', r.get_json()['error'])
        self.assertEqual(self.noi(), [])

    def test_validarea_mesajului_asistentului(self):
        ok = {'cine': 'asistent', 'tip': 'alerta', 'text': 'x'}
        for modifica, cale in (
                ({'tip': 'mesaj'}, 'corpul.tip'), ({'tip': None}, 'corpul.tip'), ({'text': ''}, 'corpul.text'),
                ({'text': 't' * 2001}, 'corpul.text'), ({'titlu': 't' * 141}, 'corpul.titlu'), ({'titlu': ''}, 'corpul.titlu'),
                ({'item_id': 'i' * 121}, 'corpul.item_id'), ({'task_id': 't' * 81}, 'corpul.task_id'),
                ({'link': 'http://x.ro'}, 'corpul.link'), ({'link': '../x'}, 'corpul.link'), ({'link': 'file:///etc/passwd'}, 'corpul.link'),
                ({'butoane': 'claude'}, 'corpul.butoane'), ({'butoane': ['sterge']}, 'corpul.butoane[0]'),
                ({'butoane': ['gata', 'gata']}, 'corpul.butoane'), ({'butoane': ['claude'] * 6}, 'corpul.butoane'),
                ({'raspuns_la': 'abc'}, 'corpul.raspuns_la'), ({'push': 'da'}, 'corpul.push'), ({'push': {'x': 1}}, 'corpul.push.x'),
                ({'push': {'prioritate': 'mare'}}, 'corpul.push.prioritate'), ({'sursa': 'scris'}, 'corpul.sursa'),
                ({'stare': 'nou'}, 'corpul.stare')):
            with self.subTest(modifica=modifica):
                r = self.client.post('/api/asistent/fir', json=dict(ok, **modifica), headers=self.h(FULL))
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn(cale, r.get_json()['error'])
        self.assertEqual(self.randuri('fir.jsonl'), [])

    def test_mesajul_asistentului_complet_se_intoarce_in_fir(self):
        r = self.scrie_asistent(tip='alerta', titlu='Backup picat', text='Ultima copie e veche.', item_id='server:backup',
                                task_id='T-1', link='wiki/job/index.md', butoane=['claude', 'amana', 'deschide'],
                                raspuns_la='m_abcdef')
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        m = self.vedere()['fir'][0]
        self.assertEqual((m['cine'], m['tip'], m['titlu'], m['item_id'], m['task_id'], m['link'], m['butoane'],
                          m['raspuns_la'], m['stare'], m['sursa']),
                         ('asistent', 'alerta', 'Backup picat', 'server:backup', 'T-1', 'wiki/job/index.md',
                          ['claude', 'amana', 'deschide'], 'm_abcdef', None, None))

    def test_retrimiterea_aceluiasi_mesaj_il_dubleaza(self):
        """Contractul n-are cheie de idempotenta: documentat, nu ascuns."""
        self.scrie_ion('acelasi')
        self.scrie_ion('acelasi')
        self.assertEqual(len(self.noi()), 2)

    def test_plafon_500_cad_intai_cele_terminate(self):
        self.scrie_randuri('fir.jsonl', [dict(id='m_%06x' % i, ts='2026-11-21T00:00:00Z', cine='ion', tip='mesaj',
                                              text='vechi %d' % i, sursa='scris', stare='nou' if i < 3 else 'gata')
                                         for i in range(500)])
        self.assertEqual(self.scrie_asistent(text='nou', loc='chat').status_code, 201)
        randuri = self.randuri('fir.jsonl')
        self.assertEqual(len(randuri), 500)
        self.assertEqual([r['id'] for r in randuri[:3]], ['m_000000', 'm_000001', 'm_000002'], 'cele nou nu cad')
        self.assertEqual(randuri[3]['id'], 'm_000004', 'a cazut cea mai veche terminata (m_000003)')
        self.assertEqual(randuri[-1]['text'], 'nou')

    def test_plafon_500_cu_toate_neprocesate_cade_cea_mai_veche(self):
        self.scrie_randuri('fir.jsonl', [dict(id='m_%06x' % i, ts='2026-11-21T00:00:00Z', cine='ion', tip='mesaj',
                                              text='vechi %d' % i, sursa='scris', stare='nou') for i in range(500)])
        self.assertEqual(self.scrie_asistent(text='nou', loc='chat').status_code, 201)
        randuri = self.randuri('fir.jsonl')
        self.assertEqual((len(randuri), randuri[0]['id'], randuri[-1]['text']), (500, 'm_000001', 'nou'))

    def test_niciun_tmp_ramas_dupa_scrieri(self):
        self.scrie_ion()
        self.scrie_asistent()
        self.assertEqual(self.lista_dir(), [], 'firul nu scrie nimic pe disc (nici fisier, nici blocare): e in baza')
        self.assertEqual(len(self.randuri('fir.jsonl')), 2)


# --------------------------------------------------------------------------- push

class Push(Baza):

    def setUp(self):
        super().setUp()
        self.date = []

        def trimite(tokeni, date, prioritate, **kw):
            self.date.append((list(tokeni), date, prioritate))
            return self.iesire

        self.iesire = {'trimise': 1, 'erori': [], 'nregistrate': []}
        self.patch(fcm, 'trimite_date', trimite)
        self.configurat = mock.patch.object(fcm, 'configurat', return_value=True)
        self.configurat.start()
        self.addCleanup(self.configurat.stop)

    def cu_push(self, prioritate='urgent', **camp):
        return self.scrie_asistent(push={'prioritate': prioritate}, **camp)

    def test_fara_push_in_cerere_nu_se_trimite_nimic(self):
        self.token_push()
        r = self.scrie_asistent()
        self.assertEqual(r.get_json()['push'], {'incercat': False, 'trimise': 0, 'erori': [], 'motiv': None})
        self.assertEqual(self.date, [])

    def test_fara_cheie_fcm_neconfigurat(self):
        self.configurat.stop()
        self.token_push()
        r = self.cu_push()
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.get_json()['push'], {'incercat': False, 'trimise': 0, 'erori': [], 'motiv': 'fcm_neconfigurat'})
        self.assertEqual(self.date, [])
        self.configurat.start()

    def test_fara_tokenuri(self):
        r = self.cu_push()
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.get_json()['push'], {'incercat': False, 'trimise': 0, 'erori': [], 'motiv': 'fara_tokenuri'})
        self.assertEqual(self.date, [])

    def test_trimitere_cu_succes(self):
        self.token_push()
        r = self.cu_push('urgent', tip='alerta', titlu='Backup picat', text='Ultima copie e veche.', item_id='server:backup',
                         butoane=['claude', 'amana', 'deschide'])
        id_ = r.get_json()['id']
        self.assertEqual(r.get_json()['push'], {'incercat': True, 'trimise': 1, 'erori': [], 'motiv': 'in_coada'})
        self.push_gata()
        tokeni, date, android = self.date[0]
        self.assertEqual((tokeni, android), ([TOKEN_FCM], 'HIGH'))
        self.assertEqual(date, {'v': '1', 'tip': 'alerta', 'msg_id': id_, 'titlu': 'Backup picat',
                                'text': 'Ultima copie e veche.', 'item_id': 'server:backup',
                                'butoane': 'claude,amana,deschide', 'prioritate': 'urgent',
                                'deschide': '/system?msg=%s' % id_})          # o alerta sta in System (v1.26)
        self.assertTrue(all(isinstance(v, str) for v in date.values()), 'FCM data: doar string-uri')

    def test_ruta_notificarii_e_locul_mesajului(self):
        """v1.26: `deschide` duce direct unde sta mesajul; editia de stiri in News, nu in System > Activity (Ion, 2026-12-13)."""
        ruta = asistent_loc.ruta
        m = {'id': 'm_1', 'cine': 'asistent', 'tip': 'rezultat'}
        stiri = {'tip': 'stiri', 'id': 'stirile-zilei', 'titlu': 'Știrile zilei'}
        self.assertEqual(ruta(dict(m, loc='activitate', ref=stiri)), '/news')
        self.assertEqual(ruta(dict(m, loc='activitate', ref=dict(stiri, id='energie'))), '/news?t=energie')
        self.assertEqual(ruta(dict(m, loc='chat', ref=stiri)), '/torq?msg=m_1', 'o cerere de stiri din chat ramane in chat')
        self.assertEqual(ruta(dict(m, loc='activitate', ref=dict(stiri, id='a b/../c'))), '/system?msg=m_1', 'un id care nu incape in ruta')
        self.assertEqual([ruta(dict(m, loc=loc)) for loc in ('chat', 'lucru', 'idei', 'sistem', 'activitate', 'stiri', None)],
                         ['/torq?msg=m_1', '/torq/work', '/torq?msg=m_1', '/system?msg=m_1', '/system?msg=m_1', '/torq?msg=m_1', '/torq?msg=m_1'])
        self.token_push()
        r = self.cu_push('silent', tip='rezultat', titlu='Știrile zilei, sâmbătă', text='Top 5', loc='activitate', ref=stiri)
        self.assertEqual(r.status_code, 201)
        self.push_gata()
        self.assertEqual(self.date[-1][1]['deschide'], '/news')

    def test_prioritatea_normal_si_silent_pleaca_cu_NORMAL(self):
        self.token_push()
        for prioritate in ('normal', 'silent'):
            self.cu_push(prioritate)
            self.push_gata()
        self.assertEqual([d[2] for d in self.date], ['NORMAL', 'NORMAL'])
        self.assertEqual([d[1]['prioritate'] for d in self.date], ['normal', 'silent'])

    def test_noaptea_normal_pleaca_silent_urgent_ramane(self):
        os.environ['ASISTENT_LINISTE'] = '22:00-07:30'
        self.acum = datetime(2026, 12, 5, 21, 30, tzinfo=timezone.utc)      # 23:30 la Bucuresti
        self.token_push()
        for prioritate in ('normal', 'urgent'):
            self.cu_push(prioritate)
            self.push_gata()
        self.assertEqual([d[1]['prioritate'] for d in self.date], ['silent', 'urgent'])
        self.assertEqual([d[2] for d in self.date], ['NORMAL', 'HIGH'])

    def test_push_gol_inseamna_prioritate_normal(self):
        self.token_push()
        r = self.scrie_asistent(push={})
        self.assertEqual(r.status_code, 201)
        self.push_gata()
        self.assertEqual(self.date[0][1]['prioritate'], 'normal')

    def test_campurile_lipsa_devin_string_gol(self):
        self.token_push()
        self.cu_push()
        self.push_gata()
        d = self.date[0][1]
        self.assertEqual((d['titlu'], d['item_id'], d['butoane']), ('', '', ''))

    def test_textul_lung_se_taie_in_octeti_nu_in_caractere(self):
        """`data` din FCM are 4096 de octeti: se taie la cel mai lung prefix care incape sub 4000, fara sa rupa
        un caracter, indiferent de cati octeti are fiecare (ASCII 1, ț 2, emoji 4)."""
        self.token_push()
        titlu, item_id = 'ă' * 140, 'i' * 120
        for text in ('ț' * 2000, '😀' * 1000, 'ab😀😀ț ' * 285):
            with self.subTest(text=text[:6]):
                self.date.clear()
                self.cu_push(text=text, titlu=titlu, item_id=item_id)
                self.push_gata()
                date = self.date[0][1]
                octeti = len(json.dumps(date, ensure_ascii=False).encode('utf-8'))
                self.assertLessEqual(octeti, 4000)
                self.assertTrue(date['text'].endswith('…'))
                prefix = date['text'][:-1]
                self.assertTrue(text.startswith(prefix.rstrip()), 'e un prefix al textului')
                self.assertGreater(octeti, 4000 - 8, 'cel mai lung prefix: nu mai incape nici un caracter (max 4 octeti + spatiu)')
                date['text'].encode('utf-8')                                    # niciun surogat, niciun caracter rupt
        self.assertEqual(self.vedere()['fir'][-1]['text'], text, 'in fir ramane intreg')

    def test_text_scurt_nu_se_atinge(self):
        self.token_push()
        self.cu_push(text='ț' * 500)
        self.push_gata()
        self.assertEqual(self.date[0][1]['text'], 'ț' * 500)

    def test_eroare_fcm_nu_da_5xx_ci_intra_in_erori(self):
        self.token_push()
        self.iesire = {'trimise': 0, 'erori': ['...aaaaaa: HTTP 503'], 'nregistrate': []}
        r = self.cu_push()
        id_ = r.get_json()['id']
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.get_json()['push'], {'incercat': True, 'trimise': 1, 'erori': [], 'motiv': 'in_coada'},
                         'raspunsul nu asteapta FCM: eroarea vine in GET')
        push = self.push_gata()
        self.assertEqual(push['erori'], ['...aaaaaa: HTTP 503'])
        self.assertEqual([(u['msg_id'], u['incercat'], u['trimise'], u['erori'], u['motiv']) for u in push['ultimele']],
                         [(id_, True, 0, ['...aaaaaa: HTTP 503'], None)])
        self.assertEqual(push['ultimele'][0]['ts'], '2026-11-22T08:00:00Z')
        self.assertEqual(len(self.vedere()['fir']), 1, 'mesajul ramane in fir')

    def test_exceptie_in_transport_nu_da_5xx(self):
        self.token_push()
        self.patch(fcm, 'trimite_date', mock.Mock(side_effect=RuntimeError('bug')))
        r = self.cu_push()
        self.assertEqual(r.status_code, 201)
        push = self.push_gata()
        self.assertEqual((push['ultimele'][0]['trimise'], push['erori']), (0, ['eroare interna la trimitere']))
        self.assertEqual(len(self.vedere()['fir']), 1)

    def test_unregistered_scoate_tokenul_din_push_json(self):
        self.token_push()
        self.token_push('alt-token-' + 'b' * 40)
        self.iesire = {'trimise': 1, 'erori': ['...aaaaaa: UNREGISTERED'], 'nregistrate': [TOKEN_FCM]}
        r = self.cu_push()
        self.assertEqual((r.get_json()['push']['trimise'], r.get_json()['push']['incercat']), (2, True), '2 destinatari puse in coada')
        push = self.push_gata()
        self.assertEqual((push['ultimele'][0]['trimise'], push['erori']), (1, ['...aaaaaa: UNREGISTERED']))
        self.assertEqual([t['token'] for t in self.tokenuri()], ['alt-token-' + 'b' * 40])

    def test_tokenul_dispare_chiar_si_cand_toate_sunt_respinse(self):
        self.token_push()
        self.iesire = {'trimise': 0, 'erori': ['x'], 'nregistrate': [TOKEN_FCM]}
        self.cu_push()
        self.push_gata()
        self.assertEqual(self.tokenuri(), [])
        self.assertEqual(self.cu_push().get_json()['push']['motiv'], 'fara_tokenuri')

    def test_push_nu_tine_blocarea_fisierelor(self):
        """Transportul ruleaza cu blocarea eliberata: o scriere din interiorul lui nu se blocheaza."""
        self.token_push()
        coduri = []

        def trimite(tokeni, date, prioritate, **kw):
            coduri.append(self.token_push('din-transport-' + 'c' * 40).status_code)
            return self.iesire
        self.patch(fcm, 'trimite_date', trimite)
        self.assertEqual(self.cu_push().status_code, 201)
        self.push_gata()
        self.assertEqual(coduri, [200])

    def test_cererea_nu_asteapta_transportul(self):
        """v1.9: FCM pleaca din firul de fundal; POST-ul raspunde cat transportul e inca blocat."""
        self.token_push()
        pornit, elibereaza = threading.Event(), threading.Event()

        def trimite(tokeni, date, prioritate, **kw):
            pornit.set()
            elibereaza.wait(10)
            return self.iesire
        self.patch(fcm, 'trimite_date', trimite)
        inceput = time.monotonic()
        r = self.cu_push()
        self.assertEqual(r.status_code, 201)
        self.assertLess(time.monotonic() - inceput, 2, 'raspunsul nu asteapta transportul')
        self.assertTrue(pornit.wait(5), 'firul de fundal a pornit trimiterea')
        self.assertFalse(elibereaza.is_set())
        self.assertEqual(self.vedere()['push']['ultimele'], [], 'inca nimic confirmat')
        elibereaza.set()
        self.assertEqual(len(self.push_gata()['ultimele']), 1)

    def test_firul_de_fundal_supravietuieste_unui_mesaj_care_ridica(self):
        self.token_push()
        self.patch(asistent, '_trimite_push', mock.Mock(side_effect=[RuntimeError('bug'), {
            'incercat': True, 'trimise': 1, 'erori': [], 'motiv': None}]))
        self.cu_push()
        self.cu_push()
        push = self.push_gata()
        self.assertEqual([(u['trimise'], u['erori']) for u in push['ultimele']], [(1, [])], 'al doilea s-a trimis')

    def test_coada_plina_refuza_mesajul_nou_cu_eroare_in_push(self):
        self.token_push()
        plina = queue.Queue(maxsize=1)
        plina.put(({'id': 'm_000000'}, 'normal'))
        self.patch(asistent, '_coada_push', plina)
        self.patch(asistent, '_asigura_lucrator', lambda: None)
        r = self.cu_push()
        id_ = r.get_json()['id']
        self.assertEqual(r.status_code, 201, 'mesajul e in fir chiar daca notificarea nu pleaca')
        self.assertEqual(r.get_json()['push'], {'incercat': False, 'trimise': 0, 'erori': ['coada de push plina'], 'motiv': None})
        self.assertEqual(self.date, [])
        ultimul = self.vedere()['push']['ultimele'][-1]
        self.assertEqual((ultimul['msg_id'], ultimul['erori']), (id_, ['coada de push plina']))
        plina.get()
        plina.task_done()

    def test_vederea_push_pastreaza_ultimele_20_si_10_erori(self):
        self.token_push()
        self.iesire = {'trimise': 0, 'erori': ['eroare-a', 'eroare-b'], 'nregistrate': []}
        for _ in range(12):
            self.cu_push()
            self.push_gata()
        push = self.vedere()['push']
        self.assertEqual(len(push['ultimele']), 12)
        self.assertEqual(push['erori'], ['eroare-a', 'eroare-b'] * 5, 'cel mult 10, cele mai noi')
        for _ in range(12):
            self.cu_push()
            self.push_gata()
        self.assertEqual(len(self.vedere()['push']['ultimele']), 20)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.dir, 'push-rezultate.json')).st_mode), 0o600)

    def test_rezultatele_ilizibile_se_ignora(self):
        os.makedirs(self.dir, exist_ok=True)
        bun = b'{"ultimele": [1, {"msg_id": 2}, {"msg_id": "m_1", "erori": [], "trimise": 1, "incercat": true}]}'
        for continut, asteptat in ((b'nu e json', 0), (b'[]', 0), (b'{"ultimele": 5}', 0), (bun, 1)):
            with open(os.path.join(self.dir, 'push-rezultate.json'), 'wb') as fh:
                fh.write(continut)
            self.assertEqual(len(self.vedere()['push']['ultimele']), asteptat, continut)

    def test_lucratorul_e_un_fir_daemon_numit(self):
        self.token_push()
        self.cu_push()
        self.push_gata()
        fir = asistent._lucrator['fir']
        self.assertTrue(fir.is_alive() and fir.daemon)
        self.assertEqual(fir.name, 'asistent-push')

    @unittest_skip_openssl
    def test_cap_la_cap_cu_cheie_reala_si_retea_inlocuita(self):
        """`blueprints/asistent` + `blueprints/fcm` fara mock pe `trimite_date`: doar `_http_post` e fals."""
        self.configurat.stop()
        dir_cont = tempfile.mkdtemp(prefix='pif-fcm-cap-')
        self.addCleanup(shutil.rmtree, dir_cont, ignore_errors=True)
        cheie = subprocess.run([OPENSSL, 'genpkey', '-algorithm', 'RSA', '-pkeyopt', 'rsa_keygen_bits:2048'],
                               capture_output=True, check=True).stdout.decode()
        cont = os.path.join(dir_cont, 'cont.json')
        with open(cont, 'w') as fh:
            json.dump({'project_id': 'p-test', 'client_email': 'c@p-test.iam', 'private_key': cheie}, fh)
        os.environ['FCM_SERVICE_ACCOUNT_FILE'] = cont
        fcm._TOKEN.update(valoare=None, expira=0.0)
        cereri = []

        def http(url, date, antete, timeout):
            cereri.append(url)
            if url == fcm.URL_TOKEN:
                return 200, b'{"access_token": "acces", "expires_in": 3600}'
            return (404, b'{}') if json.loads(date)['message']['token'].startswith('mort') else (200, b'{}')
        self.patch(fcm, '_http_post', http)
        self.patch(fcm, 'trimite_date', TRIMITE_REAL)                              # cel real (anuleaza mock-ul din setUp)
        self.token_push('viu-' + 'a' * 40)
        self.token_push('mort-' + 'b' * 40)
        self.assertTrue(self.vedere()['push']['configurat'])
        r = self.cu_push()
        imediat = r.get_json()['push']
        self.assertEqual((r.status_code, imediat['incercat'], imediat['trimise'], imediat['motiv']), (201, True, 2, 'in_coada'))
        push = self.push_gata()
        self.assertEqual((push['ultimele'][0]['incercat'], push['ultimele'][0]['trimise']), (True, 1))
        self.assertEqual(len(push['erori']), 1)
        self.assertIn('UNREGISTERED', push['erori'][0])
        self.assertEqual([t['token'] for t in self.tokenuri()], ['viu-' + 'a' * 40])
        self.assertEqual(cereri, [fcm.URL_TOKEN] + [fcm.URL_SEND % 'p-test'] * 2)
        self.assertEqual(self.date, [], 'mock-ul din setUp n-a fost folosit')


# --------------------------------------------------------------------------- tokenurile push

class TokenuriPush(Baza):

    def test_inregistrarea_pastreaza_campurile_si_nu_le_arata_in_get(self):
        r = self.token_push()
        self.assertEqual((r.status_code, r.get_json()), (200, {'ok': True}))
        t = self.tokenuri()[0]
        self.assertEqual((t['token'], t['platforma'], t['aplicatie'], t['versiune']), (TOKEN_FCM, 'android', APLICATIE, '1.0.0'))
        self.assertEqual((t['inregistrat'], t['ultima_vedere']), ('2026-11-22T08:00:00Z', '2026-11-22T08:00:00Z'))
        self.assertNotIn(TOKEN_FCM, json.dumps(self.vedere()), 'tokenurile nu ies prin GET')

    def test_upsert_pe_token_actualizeaza_ultima_vedere(self):
        self.token_push()
        self.acum = ACUM + timedelta(days=2)
        self.token_push(versiune='1.1.0')
        tokenuri = self.tokenuri()
        self.assertEqual(len(tokenuri), 1)
        self.assertEqual((tokenuri[0]['versiune'], tokenuri[0]['inregistrat'], tokenuri[0]['ultima_vedere']),
                         ('1.1.0', '2026-11-22T08:00:00Z', '2026-11-24T08:00:00Z'))

    def test_versiunea_e_optionala(self):
        r = self.client.post('/api/asistent/push/token', json={'token': TOKEN_FCM, 'platforma': 'android', 'aplicatie': APLICATIE},
                             headers=self.h(DEVICE))
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(self.tokenuri()[0]['versiune'])

    def test_validarea(self):
        ok = {'token': TOKEN_FCM, 'platforma': 'android', 'aplicatie': APLICATIE}
        for modifica, cale in (({'token': ''}, 'corpul.token'), ({'token': 'a' * 4097}, 'corpul.token'),
                               ({'token': 5}, 'corpul.token'), ({'token': 'cu spatiu'}, 'corpul.token'),
                               ({'token': 'diacritică'}, 'corpul.token'),
                               ({'platforma': 'ios'}, 'corpul.platforma'), ({'platforma': None}, 'corpul.platforma'),
                               ({'aplicatie': 'nu un pachet'}, 'corpul.aplicatie'), ({'aplicatie': 'org'}, 'corpul.aplicatie'),
                               ({'aplicatie': 'a.' * 60}, 'corpul.aplicatie'), ({'aplicatie': ''}, 'corpul.aplicatie'),
                               ({'versiune': 'v' * 41}, 'corpul.versiune'), ({'versiune': 1}, 'corpul.versiune'),
                               ({'extra': 1}, 'corpul.extra')):
            with self.subTest(modifica=modifica):
                r = self.client.post('/api/asistent/push/token', json=dict(ok, **modifica), headers=self.h(DEVICE))
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn(cale, r.get_json()['error'])
        for corp in ({k: v for k, v in ok.items() if k != c} for c in ok):
            r = self.client.post('/api/asistent/push/token', json=corp, headers=self.h(DEVICE))
            self.assertEqual(r.status_code, 400)
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'push.json')))

    def test_token_de_4096_trece(self):
        self.assertEqual(self.token_push('a' * 4096).status_code, 200)

    def test_plafon_20_de_tokenuri_raman_cele_mai_recente(self):
        for i in range(22):
            self.acum = ACUM + timedelta(minutes=i)
            self.token_push('tok%02d-' % i + 'x' * 30)
        tokeni = [t['token'] for t in self.tokenuri()]
        self.assertEqual(len(tokeni), 20)
        self.assertNotIn('tok00-' + 'x' * 30, tokeni)
        self.assertNotIn('tok01-' + 'x' * 30, tokeni)
        self.assertIn('tok21-' + 'x' * 30, tokeni)

    def test_stergerea_e_idempotenta(self):
        self.token_push()
        r = self.client.delete('/api/asistent/push/token', json={'token': TOKEN_FCM}, headers=self.h(DEVICE))
        self.assertEqual((r.status_code, r.get_json()), (200, {'ok': True, 'scos': True}))
        self.assertEqual(self.tokenuri(), [])
        r = self.client.delete('/api/asistent/push/token', json={'token': TOKEN_FCM}, headers=self.h(DEVICE))
        self.assertEqual((r.status_code, r.get_json()), (200, {'ok': True, 'scos': False}))

    def test_stergerea_valideaza(self):
        for corp, cale in (({}, 'corpul.token'), ({'token': 5}, 'corpul.token'), ({'token': 'x', 'platforma': 'android'}, 'corpul.platforma')):
            r = self.client.delete('/api/asistent/push/token', json=corp, headers=self.h(DEVICE))
            self.assertEqual(r.status_code, 400)
            self.assertIn(cale, r.get_json()['error'])

    def test_push_json_are_drepturi_600(self):
        self.token_push()
        mod = stat.S_IMODE(os.stat(os.path.join(self.dir, 'push.json')).st_mode)
        self.assertEqual(mod, 0o600)


# --------------------------------------------------------------------------- recenzia (2026-11-22)

class Surogate(Baza):
    """Un surogat izolat (`\\ud83d`) trece de `json.loads` si strica scrierea UTF-8 (500): se respinge cu 400."""

    def brut(self, metoda, cale, corp, token):
        return self.client.open(cale, method=metoda, data=corp, content_type='application/json', headers=self.h(token))

    def test_surogat_in_mesajul_lui_ion(self):
        r = self.brut('POST', '/api/asistent/fir', '{"text": "salut \\ud83d"}', DEVICE)
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
        self.assertIn('corpul.text', r.get_json()['error'])
        self.assertEqual(self.randuri('fir.jsonl'), [])

    def test_surogat_in_registru_cu_calea_campului(self):
        r = self.brut('PUT', '/api/asistent/registru',
                      json.dumps(registru(item(titlu='x \ud83d'))), FULL)
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
        self.assertIn('items[0].titlu', r.get_json()['error'])
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'registru.json')))

    def test_surogat_in_mesajul_asistentului_si_in_restul_corpurilor(self):
        for metoda, cale, corp, token in (
                ('POST', '/api/asistent/fir', '{"cine": "asistent", "tip": "info", "text": "a\\udc00"}', FULL),
                ('POST', '/api/asistent/fir', '{"cine": "asistent", "tip": "info", "text": "x", "butoane": ["\\ud800"]}', FULL),
                ('POST', '/api/asistent/actiune', '{"item_id": "\\ud83d", "actiune": "gata"}', DEVICE),
                ('POST', '/api/asistent/push/token', '{"token": "\\ud83d", "platforma": "android", "aplicatie": "a.b"}', DEVICE),
                ('POST', '/api/asistent/fir', '{"text": "x", "\\ud83d": 1}', DEVICE)):
            with self.subTest(corp=corp):
                r = self.brut(metoda, cale, corp, token)
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn('corpul', r.get_json()['error'])
        self.assertEqual(os.listdir(self.dir) if os.path.exists(self.dir) else [], [])

    def test_perechea_valida_de_surogate_e_emoji_si_trece(self):
        r = self.brut('POST', '/api/asistent/fir', '{"text": "salut \\ud83d\\ude00"}', DEVICE)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(self.noi()[0]['text'], 'salut 😀')


@unittest.skipIf(not hasattr(os, 'geteuid') or os.geteuid() == 0, 'chmod 0 nu opreste citirea pentru root / pe Windows')
class EroriDeCitire(Baza):
    """O eroare de citire (permisiuni) nu trebuie sa duca la rescrierea fisierului pornind de la nimic."""

    def fara_acces(self, nume):
        cale = os.path.join(self.dir, nume)
        os.chmod(cale, 0)
        self.addCleanup(os.chmod, cale, 0o600)
        return cale

    def test_fir_ilizibil_da_500_si_nu_pierde_mesajele(self):
        for t in ('unu', 'doi', 'trei'):
            self.assertEqual(self.scrie_ion(t).status_code, 201)
        prima = self.fisier('fir.jsonl')
        with self.baza_pica():
            for r in (self.scrie_ion('patru'), self.scrie_asistent(), self.stare('m_ffffff', 'preluat')):
                self.assertEqual(r.status_code, 500)
        self.assertEqual(self.fisier('fir.jsonl'), prima)
        self.assertEqual(len(self.randuri('fir.jsonl')), 3)

    def test_o_baza_blocata_la_scriere_da_500_dupa_asteptare_si_nu_strica_nimic(self):
        """Altcineva tine blocarea de scriere a bazei: cererea asteapta cat ii da conexiunea (aici 0,1 s), apoi 500; mesajele ramase
        raman, iar dupa eliberare scrierea reuseste."""
        self.scrie_ion('unu')
        prima = self.fisier('fir.jsonl')
        self.patch(asistent_fir.database, 'get_db', self._conexiune_scurta)
        tine = sqlite3.connect(self.db)
        tine.execute('BEGIN IMMEDIATE')
        try:
            self.assertEqual(self.scrie_ion('doi').status_code, 500)
            self.assertEqual(self.vedere()['fir'][0]['text'], 'unu', 'citirea nu e blocata de o scriere')
        finally:
            tine.rollback()
            tine.close()
        self.assertEqual(self.fisier('fir.jsonl'), prima)
        self.assertEqual(self.scrie_ion('doi').status_code, 201)

    def _conexiune_scurta(self, check_same_thread=True):
        """Ca `database.get_db`, dar cu asteptare de 0,1 s la o blocare in loc de 5 s."""
        conn = sqlite3.connect(self.db, timeout=0.1, check_same_thread=check_same_thread)
        conn.execute('PRAGMA journal_mode=WAL')
        conn.row_factory = sqlite3.Row
        return conn

    def test_citirea_cu_baza_ilizibila_da_500_nu_un_fir_gol(self):
        """Fara fir nu se raspunde cu un fir gol (clientul ar crede ca nu exista mesaje): 500, iar clientul isi pastreaza ce are."""
        self.scrie_ion('unu')
        with self.baza_pica():
            self.assertEqual(self.client.get('/api/asistent', headers=self.h(DEVICE)).status_code, 500)
            self.assertEqual(self.client.get('/api/asistent/fir/noi', headers=self.h(FULL)).status_code, 500)
        self.assertEqual([m['text'] for m in self.vedere()['fir']], ['unu'])

    def test_actiuni_ilizibile_dau_500_fara_scriere(self):
        self.pune_ok(item())
        uid = self.actiune('torqa:task-9').get_json()['uid']
        prima = self.fisier('actiuni.jsonl')
        cale = self.fara_acces('actiuni.jsonl')
        self.assertEqual(self.actiune('torqa:task-9', 'claude').status_code, 500)
        self.assertEqual(self.consuma(uid).status_code, 500)
        os.chmod(cale, 0o600)
        self.assertEqual(self.fisier('actiuni.jsonl'), prima)

    def test_tokenuri_ilizibile_dau_500_si_raman(self):
        self.token_push('A' * 40)
        self.token_push('B' * 40)
        prima = self.fisier('push.json')
        cale = self.fara_acces('push.json')
        self.assertEqual(self.token_push('C' * 40).status_code, 500)
        r = self.client.delete('/api/asistent/push/token', json={'token': 'A' * 40}, headers=self.h(DEVICE))
        self.assertEqual(r.status_code, 500)
        os.chmod(cale, 0o600)
        self.assertEqual(self.fisier('push.json'), prima)
        self.assertEqual([t['token'][0] for t in self.tokenuri()], ['A', 'B'])

    def test_registru_ilizibil_da_500_la_put(self):
        self.pune_ok(item('vechi:1'))
        prima = self.fisier('registru.json')
        cale = self.fara_acces('registru.json')
        self.assertEqual(self.pune(registru(item('nou:1'), generat='2026-11-22T07:40:00Z')).status_code, 500)
        os.chmod(cale, 0o600)
        self.assertEqual(self.fisier('registru.json'), prima)


class DateStricate(Baza):
    """Ce nu se poate citi nu se arunca tacut la rescriere: merge in `<fisier>.corupt`, o singura data. (Firul nu mai e un fisier din v49:
    liniile ilizibile ale lui fir.jsonl se pun in .corupt la import, vezi `ImportFirVechi`.)"""

    def corupt(self, nume):
        with open(os.path.join(self.dir, nume + '.corupt'), 'rb') as fh:
            return fh.read()

    def test_actiuni_stricate_se_pastreaza_in_corupt(self):
        self.pune_ok(item())
        os.makedirs(self.dir, exist_ok=True)
        with open(os.path.join(self.dir, 'actiuni.jsonl'), 'w') as fh:
            fh.write('nu e json\n')
        self.assertEqual(self.actiune().status_code, 201)
        self.assertEqual(self.corupt('actiuni.jsonl'), b'nu e json\n')

    def test_push_json_stricat_se_pastreaza_si_se_reia_de_la_zero(self):
        self.token_push('A' * 40)
        with open(os.path.join(self.dir, 'push.json'), 'wb') as fh:
            fh.write(b'\x00\x00 nu e json')
        self.assertEqual(self.token_push('B' * 40).status_code, 200)
        self.assertEqual([t['token'][0] for t in self.tokenuri()], ['B'])
        self.assertEqual(self.corupt('push.json'), b'\x00\x00 nu e json\n')

    def test_intrari_de_token_cu_alta_forma_se_pastreaza(self):
        with open(os.path.join(self.dir if os.path.isdir(self.dir) else (os.makedirs(self.dir) or self.dir), 'push.json'), 'w') as fh:
            json.dump({'tokeni': [{'token': 'bun-' + 'a' * 20}, {'fara': 'token'}, 7]}, fh)
        self.token_push('B' * 40)
        self.assertEqual(sorted(t['token'][0] for t in self.tokenuri()), ['B', 'b'])
        self.assertEqual(self.corupt('push.json').split(b'\n')[:-1], [b'{"fara": "token"}', b'7'])

    def test_registru_stricat_e_inlocuit_la_put(self):
        os.makedirs(self.dir)
        with open(os.path.join(self.dir, 'registru.json'), 'w') as fh:
            fh.write('{broken')
        self.assertEqual(self.pune(registru(item())).status_code, 200)

    def test_u2028_si_u0085_in_text_nu_rup_randul(self):
        """`splitlines` ar fi rupt randul la U+2028 / U+0085 (json.dumps nu le scapa): mesajul ar fi disparut."""
        text = 'a\u2028b\u0085c\u2029d'
        self.assertEqual(self.scrie_ion(text).status_code, 201)
        self.assertEqual(self.scrie_asistent(text='x\u2028y').status_code, 201)
        self.assertEqual(len(self.randuri('fir.jsonl')), 2)
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'fir.jsonl.corupt')))
        fir = self.vedere()['fir']
        self.assertEqual([m['text'] for m in fir], [text, 'x\u2028y'])


class ItemiAscunsi(Baza):
    """Actiunea se accepta doar pe itemi activi: a doua apasare pe butonul din notificare, dupa ce asistentul a
    preluat-o pe prima, nu face al doilea task."""

    def test_stari_neactive_dau_409_pentru_orice_actiune(self):
        self.pune_ok(item('a:claude', stare='la_claude'), item('a:gata', stare='gata'), item('a:ign', stare='ignorat'),
                     item('a:viitor', stare='amanat', amanat_pana='2026-11-22T08:00:01Z'))
        for id_ in ('a:claude', 'a:gata', 'a:ign', 'a:viitor'):
            for actiune in ('claude', 'gata', 'nu_util'):
                with self.subTest(item=id_, actiune=actiune):
                    r = self.actiune(id_, actiune)
                    self.assertEqual(r.status_code, 409, r.get_data(as_text=True))
                    self.assertIn('nu e activ', r.get_json()['error'])
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'actiuni.jsonl')))

    def test_stari_active_trec(self):
        self.pune_ok(item('a:nou', stare='nou'), item('a:vazut', stare='vazut'),
                     item('a:expirat', stare='amanat', amanat_pana='2026-11-22T07:59:59Z'))
        for id_ in ('a:nou', 'a:vazut', 'a:expirat'):
            self.assertEqual(self.actiune(id_, 'claude').status_code, 201, id_)

    def test_a_doua_apasare_dupa_ce_asistentul_a_preluat_prima(self):
        self.pune_ok(item('a:1'))
        uid = self.actiune('a:1', 'claude', din='notificare').get_json()['uid']
        self.assertEqual(self.actiune('a:1', 'claude', din='notificare').status_code, 409, 'cat asteapta')
        self.consuma(uid)
        self.pune(registru(item('a:1', stare='la_claude'), generat='2026-11-22T07:40:00Z'))
        self.assertEqual(self.actiune('a:1', 'claude', din='notificare').status_code, 409, 'dupa ce itemul a trecut la_claude')
        self.assertEqual(len(self.randuri('actiuni.jsonl')), 1)

    def test_itemul_necunoscut_ramane_404(self):
        self.pune_ok(item('a:1', stare='gata'))
        self.assertEqual(self.actiune('nu:exista').status_code, 404)


class ActiuniDinFir(Baza):
    """Un rezultat Claude ramane in fir cu butoanele lui dupa ce taskul Torqa s-a inchis si itemul a iesit din registru:
    Done, Tomorrow si Ignore nu mai dau 404 (jurnalul din 2026-11-22: 10 x 404 pe `claude:<task>`). Un item necunoscut
    si in registru, si in fir ramane 404."""

    ID = 'claude:09ce6bf2-1be3-4bd9-9d57-3c9b2024667d'

    def setUp(self):
        super().setUp()
        self.pune_ok(item('torqa:t1'))
        self.mesaj = self.scrie_asistent(tip='rezultat', item_id=self.ID, butoane=['gata', 'amana', 'ignora', 'deschide']).get_json()['id']

    def test_item_din_fir_fara_registru_primeste_actiunile_din_butoane(self):
        for actiune, extra in (('gata', {}), ('amana', {'zile': 2}), ('ignora', {}), ('nu_util', {})):
            with self.subTest(actiune=actiune):
                r = self.actiune(self.ID, actiune, din='pagina', **extra)
                self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
                self.consuma(r.get_json()['uid'])
        self.assertEqual([a['actiune'] for a in self.randuri('actiuni.jsonl')], ['gata', 'amana', 'ignora', 'nu_util'])

    def test_actiunea_trebuie_sa_fie_printre_butoanele_mesajului(self):
        self.scrie_asistent(tip='rezultat', item_id='claude:esuat', butoane=['gata', 'amana', 'deschide'])
        self.assertEqual(self.actiune('claude:esuat', 'amana').status_code, 201)
        r = self.actiune('claude:esuat', 'ignora')
        self.assertEqual(r.status_code, 400)
        self.assertIn('permise: gata, amana', r.get_json()['error'])
        r = self.actiune('claude:esuat', 'claude')
        self.assertEqual(r.status_code, 400, '`claude` nu e printre butoanele rezultatului')
        self.assertEqual(self.actiune('claude:esuat', 'deschide').status_code, 400, '`deschide` nu e actiune')

    def test_mesaj_fara_butoane_actiune_primeste_doar_nu_util(self):
        self.scrie_asistent(tip='info', item_id='x:fara', butoane=['deschide'])
        self.assertEqual(self.actiune('x:fara', 'gata').status_code, 400)
        self.assertEqual(self.actiune('x:fara', 'nu_util').status_code, 201)

    def test_item_necunoscut_nici_in_registru_nici_in_fir_ramane_404(self):
        r = self.actiune('claude:nu-exista', 'gata')
        self.assertEqual(r.status_code, 404)
        self.assertIn('fir', r.get_json()['error'])
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'actiuni.jsonl')))
        # un mesaj al lui Ion cu acelasi text nu face itemul cunoscut: doar mesajele asistentului il poarta
        self.scrie_ion('claude:nu-exista')
        self.assertEqual(self.actiune('claude:nu-exista', 'gata').status_code, 404)

    def test_aceeasi_cerere_de_doua_ori_cat_prima_asteapta_da_409_apoi_se_accepta_din_nou(self):
        uid = self.actiune(self.ID, 'gata').get_json()['uid']
        self.assertEqual(self.actiune(self.ID, 'gata').status_code, 409)
        self.assertEqual(len(self.randuri('actiuni.jsonl')), 1)
        self.consuma(uid)
        self.assertEqual(self.actiune(self.ID, 'gata').status_code, 201, 'dublu-tap dupa consum: asistentul o aplica idempotent')

    def test_item_in_registru_are_prioritate_si_isi_pastreaza_regulile(self):
        # acelasi id si in registru (cu `gata` doar), si in fir (cu `amana`): registrul decide
        self.pune_ok(item('torqa:t1'), item(self.ID, sursa='claude', actiuni=['gata']))
        self.assertEqual(self.actiune(self.ID, 'amana').status_code, 400)
        self.assertEqual(self.actiune(self.ID, 'gata').status_code, 201)

    def test_repetarea_unei_actiuni_terminale_pe_item_din_fir_nu_da_409(self):
        self.pune_ok(item('torqa:t1'), item(self.ID, sursa='claude', actiuni=['gata', 'amana', 'ignora'], stare='gata'))
        self.assertEqual(self.actiune(self.ID, 'gata').status_code, 201, 'Done apasat a doua oara')
        self.pune_ok(item('torqa:t1'), item(self.ID, sursa='claude', actiuni=['gata', 'amana', 'ignora'], stare='ignorat'),
                     generat='2026-11-22T07:40:00Z')
        uid = self.randuri('actiuni.jsonl')[0]['uid']
        self.consuma(uid)
        self.assertEqual(self.actiune(self.ID, 'ignora').status_code, 201)
        # alta actiune pe un item inchis ramane 409, ca pana acum
        self.consuma(self.randuri('actiuni.jsonl')[1]['uid'])
        self.assertEqual(self.actiune(self.ID, 'amana').status_code, 409)

    def test_itemul_inchis_fara_mesaj_in_fir_ramane_409_si_nu_se_accepta_repetarea(self):
        self.pune_ok(item('a:gata', stare='gata'))
        self.assertEqual(self.actiune('a:gata', 'gata').status_code, 409)

    def test_fara_registru_deloc_itemul_din_fir_merge(self):
        os.remove(os.path.join(self.dir, 'registru.json'))
        self.assertEqual(self.actiune(self.ID, 'gata').status_code, 201)

    def test_fara_token_401_si_dispozitivul_cu_token_bun_trece(self):
        self.assertEqual(self.client.post('/api/asistent/actiune', json={'item_id': self.ID, 'actiune': 'gata'}).status_code, 401)
        self.assertEqual(self.actiune(self.ID, 'gata', token=DEVICE).status_code, 201)

    def test_corpul_se_valideaza_la_fel_pe_calea_din_fir(self):
        for corp, camp in (({'item_id': self.ID}, 'corpul.actiune'),
                           ({'item_id': self.ID, 'actiune': 'gata', 'zile': 2}, 'corpul.zile'),
                           ({'item_id': self.ID, 'actiune': 'amana', 'zile': 32}, 'corpul.zile'),
                           ({'item_id': self.ID, 'actiune': 'gata', 'extra': 1}, 'corpul.extra')):
            with self.subTest(corp=corp):
                r = self.client.post('/api/asistent/actiune', json=corp, headers=self.h(DEVICE))
                self.assertEqual(r.status_code, 400)
                self.assertIn(camp, r.get_json()['error'])


class Via(Baza):
    """`via` il pune serverul pe mesajul lui Ion: asistentul afla de unde vine."""

    def mesaj_nou(self):
        return self.noi()[-1]

    def test_dispozitiv(self):
        self.scrie_ion(token=DEVICE)
        self.assertEqual(self.mesaj_nou()['via'], 'dispozitiv')

    def test_masina(self):
        r = self.client.post('/api/asistent/fir', json={'cine': 'ion', 'text': 'prin masina'}, headers=self.h(FULL))
        self.assertEqual(r.status_code, 201)
        self.assertEqual(self.mesaj_nou()['via'], 'masina')

    def test_sesiune(self):
        self.login()
        self.client.get('/api/asistent')
        csrf = {'X-CSRF-Token': self.client.get_cookie('csrf_token').value}
        self.assertEqual(self.client.post('/api/asistent/fir', json={'text': 'din browser'}, headers=csrf).status_code, 201)
        self.assertEqual(self.mesaj_nou()['via'], 'sesiune')

    def test_mesajul_asistentului_nu_are_via(self):
        self.scrie_asistent()
        self.assertIsNone(self.vedere()['fir'][-1]['via'])

    def test_clientul_nu_poate_pune_via(self):
        for token in (DEVICE, FULL):
            r = self.client.post('/api/asistent/fir', json={'cine': 'ion', 'text': 'x', 'via': 'masina'}, headers=self.h(token))
            self.assertEqual(r.status_code, 400)
            self.assertIn('corpul.via', r.get_json()['error'])

    def test_via_apare_si_in_get_asistent(self):
        self.scrie_ion(token=DEVICE)
        self.assertEqual(self.vedere()['fir'][0]['via'], 'dispozitiv')


class Linkuri(Baza):
    """`link` ajunge in notificari si in aplicatie: fara cai care ies din vault, fara https care ascunde host-ul."""

    OK = ('wiki/job/Foo bar.md', 'wiki/a%20b.md', 'x.md', './x', 'wiki/job/a..b.md', 'https://pif.iupif.org/torqa/?a=1&b=%2F',
          'https://exemplu.ro:8443/x#y')
    REFUZATE = (
        ('https:// fara host', 'https://'), ('https:/// fara host', 'https:///x'), ('https cu cale doar', 'https:///etc/passwd'),
        ('https port gol', 'https://:443/x'), ('userinfo', 'https://u:p@evil.example/x'), ('userinfo simplu', 'https://ion@evil.example/'),
        ('https cu spatiu', 'https://exemplu.ro/a b'), ('https cu backslash', 'https://exemplu.ro\\@evil.example/'),
        ('https port gresit', 'https://exemplu.ro:99999/x'),
        ('%2e%2e', '%2e%2e/x'), ('%2E%2E majuscule', 'wiki/%2E%2E/x'), ('%2f', 'wiki%2f..%2fx'), ('%5c', 'wiki%5cx'), ('%00', 'x%00.md'),
        ('..', 'a/../b'), ('doar ..', '..'), ('absolut', '/etc/passwd'), ('backslash', 'a\\b'), ('schema', 'javascript:alert(1)'),
        ('schema data', 'data:text/html,x'), ('cu doua puncte', 'wiki/a:b.md'), ('//host', '//evil.example/x'),
        ('RLO', 'wiki/\u202emd.xe'), ('LRI', 'wiki/\u2066x'), ('PDI', 'wiki/x\u2069'), ('LRE', 'a\u202ab'), ('PDF', 'a\u202cb'),
        ('LRM', 'a\u200eb'), ('ALM', 'a\u061cb'), ('bidi in https', 'https://exemplu.ro/\u202ex'),
        ('control', 'a\x01b'), ('tab', 'a\tb'), ('newline', 'a\nb'), ('DEL', 'a\x7fb'), ('C1', 'a\x85b'), ('NUL', 'a\x00b'),
        ('U+2028', 'a\u2028b'),
    )

    def test_acceptate(self):
        for link in self.OK:
            with self.subTest(link=link):
                r = self.scrie_asistent(link=link)
                self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
                self.assertEqual(self.vedere()['fir'][-1]['link'], link)

    def test_refuzate_in_fir_si_in_registru(self):
        for nume, link in self.REFUZATE:
            with self.subTest(nume):
                r = self.scrie_asistent(link=link)
                self.assertEqual(r.status_code, 400, (link, r.get_data(as_text=True)))
                self.assertIn('corpul.link', r.get_json()['error'])
                r = self.pune(registru(item(link=link)))
                self.assertEqual(r.status_code, 400, (link, r.get_data(as_text=True)))
                self.assertIn('items[0].link', r.get_json()['error'])
        self.assertEqual(self.randuri('fir.jsonl'), [])
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'registru.json')))


# --------------------------------------------------------------------------- v1.1: ref, tinta, alegere

REF = {'tip': 'decizie', 'id': 'pc-job:dec-7', 'titlu': 'Reinstalare Windows?', 'sursa': 'pc-job',
       'masina': 'pc-job', 'mod': 'raspuns'}
OPTIUNI = [{'id': 'pc-job', 'eticheta': 'PC job'}, {'id': 'ionpc', 'eticheta': 'IONPC'}]


class RefTintaAlegere(Baza):

    def test_ref_si_tinta_se_stocheaza_si_se_intorc(self):
        r = self.scrie_ion('Amana pe diseara', ref=REF, tinta='pc-job')
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        m = self.noi()[0]
        self.assertEqual((m['ref'], m['tinta'], m['alegere']), (REF, 'pc-job', None))
        self.assertEqual(self.vedere()['fir'][0]['ref'], REF)
        self.assertEqual(self.randuri('fir.jsonl')[0]['ref'], REF)

    def test_fara_ref_si_tinta_ref_e_null_si_tinta_auto(self):
        self.scrie_ion('simplu')
        m = self.noi()[0]
        self.assertEqual((m['ref'], m['tinta'], m['alegere']), (None, 'auto', None))

    def test_ref_minim_primeste_valorile_implicite(self):
        self.scrie_ion('x', ref={'tip': 'item', 'id': 'torqa:task-9', 'titlu': 'Task'})
        self.assertEqual(self.noi()[0]['ref'], {'tip': 'item', 'id': 'torqa:task-9', 'titlu': 'Task', 'sursa': None,
                                                'masina': None, 'mod': 'discuta'})

    def test_toate_tipurile_de_ref_si_toate_tintele(self):
        for tip in ('item', 'decizie', 'verificare', 'job', 'istoric'):
            with self.subTest(tip=tip):
                r = self.scrie_ion('x', ref={'tip': tip, 'id': 'a', 'titlu': 'b', 'mod': 'discuta'})
                self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
                self.acum += timedelta(minutes=2)
        for tinta in ('auto', 'server', 'pc-job', 'ionpc'):
            with self.subTest(tinta=tinta):
                self.assertEqual(self.scrie_ion('x', tinta=tinta).status_code, 201)
                self.acum += timedelta(minutes=2)

    def test_limitele_de_lungime_trec(self):
        ref = {'tip': 'istoric', 'id': 'i' * 160, 'titlu': 't' * 140, 'sursa': 's' * 40}
        self.assertEqual(self.scrie_ion('x', ref=ref).status_code, 201)

    def test_mod_raspuns_doar_la_decizie(self):
        for tip in ('item', 'verificare', 'job', 'istoric'):
            with self.subTest(tip=tip):
                r = self.scrie_ion('x', ref=dict(REF, tip=tip))
                self.assertEqual(r.status_code, 400)
                self.assertIn('corpul.ref.mod', r.get_json()['error'])
        self.assertEqual(self.scrie_ion('x', ref=dict(REF, tip='item', mod='discuta')).status_code, 201)
        self.assertEqual(self.scrie_ion('x', ref=REF).status_code, 201)

    def test_validarea_ref_si_tinta_cu_calea_campului(self):
        ok = {'tip': 'item', 'id': 'a', 'titlu': 'b'}
        for corp, cale in (
                ({'ref': 'x'}, 'corpul.ref'), ({'ref': []}, 'corpul.ref'),
                ({'ref': dict(ok, x=1)}, 'corpul.ref.x'),
                ({'ref': {k: v for k, v in ok.items() if k != 'tip'}}, 'corpul.ref.tip'),
                ({'ref': {k: v for k, v in ok.items() if k != 'id'}}, 'corpul.ref.id'),
                ({'ref': {k: v for k, v in ok.items() if k != 'titlu'}}, 'corpul.ref.titlu'),
                ({'ref': dict(ok, tip='altceva')}, 'corpul.ref.tip'), ({'ref': dict(ok, tip=3)}, 'corpul.ref.tip'),
                ({'ref': dict(ok, id='')}, 'corpul.ref.id'), ({'ref': dict(ok, id=7)}, 'corpul.ref.id'),
                ({'ref': dict(ok, id='i' * 161)}, 'corpul.ref.id'), ({'ref': dict(ok, id='a\nb')}, 'corpul.ref.id'),
                ({'ref': dict(ok, titlu='')}, 'corpul.ref.titlu'), ({'ref': dict(ok, titlu='t' * 141)}, 'corpul.ref.titlu'),
                ({'ref': dict(ok, sursa='s' * 41)}, 'corpul.ref.sursa'), ({'ref': dict(ok, sursa=3)}, 'corpul.ref.sursa'),
                ({'ref': dict(ok, sursa='')}, 'corpul.ref.sursa'), ({'ref': dict(ok, masina=3)}, 'corpul.ref.masina'),
                ({'ref': dict(ok, mod=3)}, 'corpul.ref.mod'), ({'ref': dict(ok, tip=None)}, 'corpul.ref.tip'),
                ({'ref': dict(ok, masina='laptop')}, 'corpul.ref.masina'), ({'ref': dict(ok, masina='auto')}, 'corpul.ref.masina'),
                ({'ref': dict(ok, mod='altul')}, 'corpul.ref.mod'),
                ({'tinta': 'laptop'}, 'corpul.tinta'), ({'tinta': 5}, 'corpul.tinta'),
                ({'alegere': 'pc-job'}, 'corpul.alegere'),
                ({'alegere': 'pc-job', 'raspuns_la': None}, 'corpul.raspuns_la')):
            with self.subTest(corp=corp):
                r = self.client.post('/api/asistent/fir', json=dict({'text': 'x'}, **corp), headers=self.h(DEVICE))
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn(cale, r.get_json()['error'])
        self.assertEqual(self.randuri('fir.jsonl'), [])

    def test_alegere_cu_tip_gresit_si_prea_lunga_da_400(self):
        for alegere in (5, '', 'a' * 41):
            with self.subTest(alegere=alegere):
                r = self.scrie_ion('x', alegere=alegere, raspuns_la='m_abcdef')
                self.assertEqual(r.status_code, 400)
                self.assertIn('corpul.alegere', r.get_json()['error'])

    def test_fara_token_401_si_masina_cu_cine_ion_poate_trimite_ref(self):
        r = self.client.post('/api/asistent/fir', json={'text': 'x', 'ref': REF, 'tinta': 'ionpc'})
        self.assertEqual(r.status_code, 401)
        r = self.client.post('/api/asistent/fir', json={'cine': 'ion', 'text': 'x', 'ref': REF, 'tinta': 'ionpc'},
                             headers=self.h(FULL))
        self.assertEqual(r.status_code, 201)
        self.assertEqual((self.noi()[0]['ref'], self.noi()[0]['tinta']), (REF, 'ionpc'))

    def test_ref_intors_de_server_se_poate_retrimite_neschimbat(self):
        """Serverul intoarce `ref` cu sursa/masina null si `mod` pus; asistentul il repeta pe raspuns (fir/noi ->
        POST), iar Torqa il retrimite din GET: ambele trebuie sa treaca."""
        self.assertEqual(self.scrie_ion('x', ref={'tip': 'item', 'id': 'torqa:t-1', 'titlu': 'Task'}).status_code, 201)
        ref = self.noi()[0]['ref']
        self.assertEqual(ref, {'tip': 'item', 'id': 'torqa:t-1', 'titlu': 'Task', 'sursa': None, 'masina': None,
                               'mod': 'discuta'})
        r = self.scrie_asistent(tip='rezultat', ref=ref)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        r = self.scrie_ion('din GET', ref=self.vedere()['fir'][0]['ref'])
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        fir = self.vedere()['fir']
        self.assertEqual([m['ref'] for m in fir], [ref] * 3, 'acelasi ref, nealterat, dupa doua tururi')

    def test_ref_plin_se_retrimite_si_el(self):
        self.scrie_ion('x', ref=REF)
        ref = self.noi()[0]['ref']
        self.assertEqual(ref, REF)
        self.assertEqual(self.scrie_asistent(tip='rezultat', ref=ref).status_code, 201)
        self.assertEqual(self.scrie_ion('din GET', ref=ref).status_code, 201)

    def test_null_in_ref_ca_lipsa(self):
        ok = {'tip': 'decizie', 'id': 'a', 'titlu': 'b'}
        for extra in ({'sursa': None}, {'masina': None}, {'mod': None}, {'sursa': None, 'masina': None, 'mod': None}):
            with self.subTest(extra=extra):
                self.assertEqual(self.scrie_ion('x', ref=dict(ok, **extra)).status_code, 201)
                self.acum += timedelta(minutes=2)
        for m in self.noi():
            self.assertEqual(m['ref'], {'tip': 'decizie', 'id': 'a', 'titlu': 'b', 'sursa': None, 'masina': None, 'mod': 'discuta'})

    def test_mod_null_nu_ocoleste_regula_raspuns_doar_la_decizie(self):
        r = self.scrie_ion('x', ref={'tip': 'item', 'id': 'a', 'titlu': 'b', 'mod': 'raspuns', 'sursa': None})
        self.assertEqual(r.status_code, 400)
        self.assertIn('corpul.ref.mod', r.get_json()['error'])

    def test_null_pe_campurile_optionale_ale_lui_ion_ca_lipsa(self):
        r = self.scrie_ion('x', ref=None, tinta=None, alegere=None)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        m = self.noi()[0]
        self.assertEqual((m['ref'], m['tinta'], m['alegere']), (None, 'auto', None))
        r = self.scrie_ion('x', alegere=None, raspuns_la='m_abcdef')
        self.assertEqual(r.status_code, 201, 'alegere null = reply obisnuit, fara verificarea intrebarii')

    def test_alegere_nenula_fara_raspuns_la_ramane_400_si_cu_null_pe_raspuns_la_la_fel(self):
        for corp in ({'alegere': 'pc-job'}, {'alegere': 'pc-job', 'raspuns_la': None}):
            with self.subTest(corp=corp):
                self.assertEqual(self.scrie_ion('x', **corp).status_code, 400)

    def test_mesajele_vechi_fara_campurile_noi_se_citesc(self):
        self.scrie_randuri('fir.jsonl', [{'id': 'm_000001', 'ts': '2026-11-22T07:00:00Z', 'cine': 'ion', 'tip': 'mesaj',
                                          'text': 'vechi', 'sursa': 'scris', 'stare': 'nou'},
                                         {'id': 'm_000002', 'ts': '2026-11-22T07:00:00Z', 'cine': 'asistent', 'tip': 'info',
                                          'text': 'vechi'}])
        ion, asistent = self.vedere()['fir']
        self.assertEqual((ion['ref'], ion['tinta'], ion['optiuni'], ion['raspuns']), (None, 'auto', [], None))
        self.assertEqual((asistent['ref'], asistent['tinta'], asistent['masina']), (None, None, None))


# --------------------------------------------------------------------------- v1.1: mesajul asistentului

class RefTaskProiectV16(Baza):
    """v1.6: `ref.tip` primeste si `task` si `proiect` (asistentul din orice ecran Torqa)."""

    def test_get_anunta_tipurile_de_ref(self):
        tipuri = self.vedere()['ref_tipuri']
        self.assertEqual(tipuri, ['item', 'decizie', 'verificare', 'job', 'istoric', 'task', 'proiect', 'vault', 'stiri', 'stiri-articol'])
        self.assertEqual(self.vedere(FULL)['ref_tipuri'], tipuri, 'la fel si cu tokenul de masina')

    def test_task_si_proiect_se_stocheaza_si_se_intorc_cum_au_fost_trimise(self):
        for tip, id_, sursa in (('task', 'torqa:task-42', 'torqa'), ('proiect', 'pif:proiect-7', 'pif')):
            with self.subTest(tip=tip):
                ref = {'tip': tip, 'id': id_, 'titlu': 'Titlu deschis', 'sursa': sursa, 'masina': None, 'mod': 'discuta'}
                r = self.scrie_ion('Ce mai e de facut aici?', ref=ref)
                self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
                self.assertEqual(self.randuri('fir.jsonl')[-1]['ref'], ref)
                self.assertEqual(self.vedere()['fir'][-1]['ref'], ref)
                self.assertEqual(self.noi()[-1]['ref'], ref)
                self.acum += timedelta(minutes=2)

    def test_ref_minim_de_task_primeste_valorile_implicite(self):
        self.assertEqual(self.scrie_ion('x', ref={'tip': 'task', 'id': 't-1', 'titlu': 'T'}).status_code, 201)
        self.assertEqual(self.noi()[0]['ref'], {'tip': 'task', 'id': 't-1', 'titlu': 'T', 'sursa': None,
                                                'masina': None, 'mod': 'discuta'})

    def test_mod_raspuns_refuzat_la_task_si_proiect(self):
        for tip in ('task', 'proiect'):
            with self.subTest(tip=tip):
                r = self.scrie_ion('x', ref={'tip': tip, 'id': 'a', 'titlu': 'b', 'mod': 'raspuns'})
                self.assertEqual(r.status_code, 400)
                self.assertIn('corpul.ref.mod', r.get_json()['error'])
        self.assertEqual(self.randuri('fir.jsonl'), [])

    def test_tip_necunoscut_ramane_400(self):
        for tip in ('altceva', 'Task', 'proiecte', 'lista', ''):
            with self.subTest(tip=tip):
                r = self.scrie_ion('x', ref={'tip': tip, 'id': 'a', 'titlu': 'b'})
                self.assertEqual(r.status_code, 400)
                self.assertIn('corpul.ref.tip', r.get_json()['error'])

    def test_limitele_ref_raman_si_la_task(self):
        ok = {'tip': 'task', 'id': 'i' * 160, 'titlu': 't' * 140, 'sursa': 's' * 40}
        self.assertEqual(self.scrie_ion('x', ref=ok).status_code, 201)
        for camp, valoare in (('id', 'i' * 161), ('titlu', 't' * 141), ('sursa', 's' * 41)):
            with self.subTest(camp=camp):
                r = self.scrie_ion('x', ref=dict(ok, **{camp: valoare}))
                self.assertEqual(r.status_code, 400)
                self.assertIn('corpul.ref.' + camp, r.get_json()['error'])

    def test_fara_token_401(self):
        r = self.client.post('/api/asistent/fir', json={'text': 'x', 'ref': {'tip': 'task', 'id': 'a', 'titlu': 'b'}})
        self.assertEqual(r.status_code, 401)

    def test_mesajul_asistentului_primeste_ref_task_si_proiect(self):
        for tip in ('task', 'proiect'):
            with self.subTest(tip=tip):
                ref = {'tip': tip, 'id': 'x:1', 'titlu': 'T', 'sursa': 'torqa', 'masina': 'ionpc', 'mod': 'discuta'}
                r = self.scrie_asistent(tip='rezultat', ref=ref)
                self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
                self.assertEqual(self.vedere()['fir'][-1]['ref'], ref)
                self.acum += timedelta(minutes=2)
        r = self.scrie_asistent(tip='info', ref={'tip': 'proiect', 'id': 'a', 'titlu': 'b', 'mod': 'raspuns'})
        self.assertEqual(r.status_code, 400)
        self.assertIn('corpul.ref.mod', r.get_json()['error'])
        r = self.scrie_asistent(tip='info', ref={'tip': 'nou', 'id': 'a', 'titlu': 'b'})
        self.assertEqual(r.status_code, 400)
        self.assertIn('corpul.ref.tip', r.get_json()['error'])


class RefVaultV120(Baza):
    """v1.20: `ref.tip` primeste si `vault` (calea unei note sau a unui fisier din vault) si, doar la el, `pagina`."""

    def setUp(self):
        super().setUp()
        self.vault, _insync = vault_de_proba(self.dir_temp())
        from utils import set_app_setting
        set_app_setting('obsidian_vault_path', self.vault)
        reseteaza_lista()
        self.addCleanup(reseteaza_lista)

    def ref(self, id_='wiki/job/a.md', **camp):
        return {'tip': 'vault', 'id': id_, 'titlu': 'F07801 · Familie · Faults', **camp}

    def test_get_anunta_vault_in_ref_tipuri(self):
        for token in (DEVICE, FULL):
            self.assertEqual(self.vedere(token)['ref_tipuri'][-3], 'vault')
            self.assertEqual(self.vedere(token)['ref_tipuri'],
                             ['item', 'decizie', 'verificare', 'job', 'istoric', 'task', 'proiect', 'vault', 'stiri', 'stiri-articol'])

    def test_nota_se_stocheaza_si_se_intoarce_peste_tot(self):
        for token in (DEVICE, FULL):
            with self.subTest(token=token):
                r = self.scrie_ion('Explica nota', token=token, ref=self.ref())
                self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
                asteptat = {'tip': 'vault', 'id': 'wiki/job/a.md', 'titlu': 'F07801 · Familie · Faults', 'sursa': None,
                            'masina': None, 'mod': 'discuta', 'pagina': None}
                self.assertEqual(self.randuri('fir.jsonl')[-1]['ref'], asteptat)
                self.assertEqual(self.vedere()['fir'][-1]['ref'], asteptat)
                self.assertEqual(self.noi()[-1]['ref'], asteptat)
                self.acum += timedelta(minutes=2)

    def test_pdf_cu_pagina(self):
        r = self.scrie_ion('Ce scrie aici?', ref=self.ref('raw/manual.pdf', titlu='List Manual · p. 809', pagina=809))
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        for ref in (self.randuri('fir.jsonl')[-1]['ref'], self.vedere()['fir'][-1]['ref'], self.noi()[-1]['ref']):
            self.assertEqual((ref['tip'], ref['id'], ref['titlu'], ref['pagina']), ('vault', 'raw/manual.pdf', 'List Manual · p. 809', 809))

    def test_pagina_la_limite(self):
        for pagina in (1, 100000):
            with self.subTest(pagina=pagina):
                r = self.scrie_ion('x', ref=self.ref('raw/manual.pdf', pagina=pagina))
                self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
                self.assertEqual(self.noi()[-1]['ref']['pagina'], pagina)
                self.acum += timedelta(minutes=2)

    def test_pagina_null_e_ca_lipsa(self):
        self.assertEqual(self.scrie_ion('x', ref=self.ref(pagina=None)).status_code, 201)
        self.assertIsNone(self.noi()[-1]['ref']['pagina'])

    def test_pagina_invalida_da_400_cu_calea_campului(self):
        for pagina in (0, -1, 100001, 'x', '12', 1.5, True, [3], {'n': 3}):
            with self.subTest(pagina=pagina):
                r = self.scrie_ion('x', ref=self.ref('raw/manual.pdf', pagina=pagina))
                self.assertEqual(r.status_code, 400)
                self.assertIn('corpul.ref.pagina', r.get_json()['error'])
        self.assertEqual(self.randuri('fir.jsonl'), [])

    def test_pagina_pe_alt_tip_e_camp_necunoscut(self):
        for tip in ('item', 'decizie', 'verificare', 'job', 'istoric', 'task', 'proiect'):
            for pagina in (3, None):
                with self.subTest(tip=tip, pagina=pagina):
                    r = self.scrie_ion('x', ref={'tip': tip, 'id': 'a', 'titlu': 'b', 'pagina': pagina})
                    self.assertEqual(r.status_code, 400)
                    self.assertIn('corpul.ref.pagina', r.get_json()['error'])
        r = self.scrie_asistent(tip='info', ref={'tip': 'task', 'id': 'a', 'titlu': 'b', 'pagina': 3})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.randuri('fir.jsonl'), [])

    def test_caile_refuzate_dau_400_cu_acelasi_mesaj(self):
        """Invalida, cu `..`, exclusa pentru dispozitiv, inexistenta, folder: nimic nu spune care dintre ele a fost."""
        rele = ('wiki/../tools/x.md', '../afara/scapa.pdf', 'wiki/job/../../tools/x.md', '/etc/passwd', 'C:/Windows/x.md', '.claude/regula.md',
                'wiki/personal/secret.md', 'references/privat.md', 'tools/x.md', 'raw/clienti/secret.pdf', 'raw/legatura.pdf',
                'wiki/job/nu-exista.md', 'raw/nu-exista.pdf', 'wiki/job', 'wiki/job/.ascuns.txt', 'wiki/job/scapa.pdf')
        mesaje = set()
        for rel in rele:
            with self.subTest(rel=rel):
                r = self.scrie_ion('x', ref=self.ref(rel))
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                mesaje.add(r.get_json()['error'])
        self.assertEqual(len(mesaje), 1, mesaje)
        self.assertNotIn('secret', mesaje.pop())
        self.assertEqual(self.randuri('fir.jsonl'), [])

    def test_ce_nu_poate_citi_identitatea_nu_poate_referi(self):
        """Excluderile sunt ale celui care trimite: dispozitivul 400, sesiunea si masina trec (citesc tot)."""
        exclus = 'wiki/personal/secret.md'
        self.assertEqual(self.scrie_ion('x', token=DEVICE, ref=self.ref(exclus)).status_code, 400)
        self.assertEqual(self.scrie_ion('x', token=DEVICE, ref=self.ref('raw/clienti/secret.pdf')).status_code, 400)
        self.assertEqual(self.scrie_ion('x', token=FULL, ref=self.ref(exclus)).status_code, 201)
        self.acum += timedelta(minutes=2)
        self.assertEqual(self.login().status_code, 200)                    # de aici clientul poarta sesiunea, care castiga peste Bearer
        self.client.get('/api/asistent')                                   # cookie-ul csrf vine cu primul raspuns
        csrf = {'X-CSRF-Token': self.client.get_cookie('csrf_token').value}
        r = self.client.post('/api/asistent/fir', json={'text': 'x', 'ref': self.ref('raw/clienti/secret.pdf')}, headers=csrf)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))

    def test_mesajul_asistentului_cu_ref_vault(self):
        r = self.scrie_asistent(tip='rezultat', ref=self.ref('raw/manual.pdf', pagina=14))
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual(self.vedere()['fir'][-1]['ref']['pagina'], 14)
        r = self.scrie_asistent(tip='info', ref=self.ref('wiki/job/nu-exista.md'))
        self.assertEqual(r.status_code, 400)
        self.assertIn('corpul.ref.id', r.get_json()['error'])

    def test_id_pana_la_400_de_caractere_doar_la_vault(self):
        lung = 'wiki/job/' + ''.join('x' * 100 + '/' for _ in range(3)) + 'f' * 85 + '.md'
        self.assertEqual(len(lung), 400)
        scrie_in_vault(self.vault, lung, '# lung\n')
        self.assertEqual(self.scrie_ion('x', ref=self.ref(lung)).status_code, 201)
        r = self.scrie_ion('x', ref=self.ref('w' + lung))
        self.assertEqual(r.status_code, 400)
        self.assertIn('corpul.ref.id', r.get_json()['error'])
        r = self.scrie_ion('x', ref={'tip': 'task', 'id': 'i' * 161, 'titlu': 'b'})
        self.assertEqual(r.status_code, 400, 'celelalte tipuri raman la 160')
        self.assertEqual(self.scrie_ion('x', ref={'tip': 'task', 'id': 'i' * 160, 'titlu': 'b'}).status_code, 201)

    def test_titlul_ramane_obligatoriu_si_cu_limita(self):
        ok = self.ref()
        for camp, valoare in (('titlu', ''), ('titlu', 't' * 141), ('titlu', 3), ('mod', 'raspuns'), ('sursa', 's' * 41), ('masina', 'laptop')):
            with self.subTest(camp=camp):
                r = self.scrie_ion('x', ref=dict(ok, **{camp: valoare}))
                self.assertEqual(r.status_code, 400)
                self.assertIn('corpul.ref.' + camp, r.get_json()['error'])
        r = self.scrie_ion('x', ref={k: v for k, v in ok.items() if k != 'titlu'})
        self.assertEqual(r.status_code, 400)
        self.assertIn('corpul.ref.titlu', r.get_json()['error'])
        self.assertEqual(self.scrie_ion('x', ref=dict(ok, titlu='t' * 140)).status_code, 201)

    def test_calea_se_pastreaza_normalizata(self):
        r = self.scrie_ion('x', ref=self.ref('wiki//job\\a.md'))
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual(self.noi()[-1]['ref']['id'], 'wiki/job/a.md')

    def test_ref_intors_de_server_se_poate_retrimite(self):
        self.assertEqual(self.scrie_ion('x', ref=self.ref('raw/manual.pdf', pagina=5)).status_code, 201)
        ref = self.noi()[-1]['ref']
        self.acum += timedelta(minutes=2)
        self.assertEqual(self.scrie_ion('din GET', ref=ref).status_code, 201)
        self.assertEqual([m['ref'] for m in self.noi()], [ref, ref])

    def test_vault_neconfigurat_da_acelasi_400(self):
        from utils import set_app_setting
        set_app_setting('obsidian_vault_path', os.path.join(self.vault, 'nu-exista'))
        r = self.scrie_ion('x', ref=self.ref())
        self.assertEqual(r.status_code, 400)
        r2 = self.scrie_ion('x', ref=self.ref('wiki/job/nu-exista.md'))
        self.assertEqual(r.get_json(), r2.get_json())

    def test_fara_token_401(self):
        r = self.client.post('/api/asistent/fir', json={'text': 'x', 'ref': self.ref()})
        self.assertEqual(r.status_code, 401)


class MesajAsistentV11(Baza):

    def test_intrebare_cu_optiuni_masina_si_ref_se_intorc(self):
        r = self.scrie_asistent(tip='intrebare', text='Unde sa rulez?', optiuni=OPTIUNI, ref=REF)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        m = self.vedere()['fir'][0]
        self.assertEqual((m['tip'], m['optiuni'], m['ref'], m['raspuns'], m['masina'], m['tinta']),
                         ('intrebare', OPTIUNI, REF, None, None, None))

    def test_asteapta_cu_server_si_anuleaza(self):
        optiuni = [{'id': 'server', 'eticheta': 'Run on Server instead'}, {'id': 'anuleaza', 'eticheta': 'Cancel'}]
        r = self.scrie_asistent(tip='asteapta', text='PC job e oprit', optiuni=optiuni, masina='pc-job')
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        m = self.vedere()['fir'][0]
        self.assertEqual((m['tip'], m['optiuni'], m['masina']), ('asteapta', optiuni, 'pc-job'))

    def test_masina_si_ref_pe_lucreaza_si_rezultat(self):
        for tip in ('lucreaza', 'rezultat'):
            with self.subTest(tip=tip):
                r = self.scrie_asistent(tip=tip, masina='ionpc', ref=dict(REF, mod='discuta'))
                self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        fir = self.vedere()['fir']
        self.assertEqual([(m['masina'], m['ref']['mod']) for m in fir], [('ionpc', 'discuta')] * 2)

    def test_campurile_noi_null_sunt_ca_lipsa(self):
        r = self.scrie_asistent(tip='info', optiuni=None, masina=None, ref=None)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        m = self.vedere()['fir'][0]
        self.assertEqual((m['optiuni'], m['masina'], m['ref']), ([], None, None))

    def test_optiuni_la_limite_trec(self):
        patru = [{'id': 'o%d' % i, 'eticheta': 'e'} for i in range(4)]
        self.assertEqual(self.scrie_asistent(tip='intrebare', optiuni=patru).status_code, 201)
        limite = [{'id': 'i' * 40, 'eticheta': 'e' * 60}]
        self.assertEqual(self.scrie_asistent(tip='asteapta', optiuni=limite).status_code, 201)

    def test_validarea_optiunilor_masinii_si_ref(self):
        o = {'id': 'pc-job', 'eticheta': 'PC job'}
        for modifica, cale in (
                ({}, 'corpul.optiuni'), ({'optiuni': None}, 'corpul.optiuni'), ({'optiuni': []}, 'corpul.optiuni'),
                ({'optiuni': 'pc-job'}, 'corpul.optiuni'), ({'optiuni': [o] * 2}, 'corpul.optiuni[1].id'),
                ({'optiuni': [dict(o, id='x%d' % i) for i in range(5)]}, 'corpul.optiuni'),
                ({'optiuni': ['pc-job']}, 'corpul.optiuni[0]'), ({'optiuni': [dict(o, x=1)]}, 'corpul.optiuni[0].x'),
                ({'optiuni': [{'eticheta': 'e'}]}, 'corpul.optiuni[0].id'),
                ({'optiuni': [{'id': 'a'}]}, 'corpul.optiuni[0].eticheta'),
                ({'optiuni': [dict(o, id='')]}, 'corpul.optiuni[0].id'), ({'optiuni': [dict(o, id=3)]}, 'corpul.optiuni[0].id'),
                ({'optiuni': [dict(o, id='i' * 41)]}, 'corpul.optiuni[0].id'),
                ({'optiuni': [dict(o, eticheta='')]}, 'corpul.optiuni[0].eticheta'),
                ({'optiuni': [dict(o, eticheta='e' * 61)]}, 'corpul.optiuni[0].eticheta'),
                ({'optiuni': [dict(o, eticheta='a\nb')]}, 'corpul.optiuni[0].eticheta'),
                ({'optiuni': [o], 'masina': 'laptop'}, 'corpul.masina'), ({'optiuni': [o], 'masina': 3}, 'corpul.masina'),
                ({'optiuni': [o], 'ref': 'x'}, 'corpul.ref'), ({'optiuni': [o], 'ref': dict(REF, tip='item')}, 'corpul.ref.mod'),
                ({'optiuni': [o], 'ref': dict(REF, x=1)}, 'corpul.ref.x')):
            with self.subTest(modifica=modifica):
                r = self.client.post('/api/asistent/fir', json=dict({'cine': 'asistent', 'tip': 'intrebare', 'text': 'x'},
                                                                    **modifica), headers=self.h(FULL))
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn(cale, r.get_json()['error'])
        self.assertEqual(self.randuri('fir.jsonl'), [])

    def test_optiuni_nu_trec_la_alte_tipuri(self):
        for tip in ('brief', 'alerta', 'raspuns', 'lucreaza', 'rezultat', 'info'):
            with self.subTest(tip=tip):
                r = self.scrie_asistent(tip=tip, optiuni=OPTIUNI)
                self.assertEqual(r.status_code, 400)
                self.assertIn('corpul.optiuni', r.get_json()['error'])

    def test_dispozitivul_nu_scrie_intrebari(self):
        r = self.client.post('/api/asistent/fir', json={'cine': 'asistent', 'tip': 'intrebare', 'text': 'x',
                                                         'optiuni': OPTIUNI}, headers=self.h(DEVICE))
        self.assertEqual(r.status_code, 403)

    def test_push_la_intrebare_pleaca_cu_tipul_nou(self):
        os.environ['FCM_SERVICE_ACCOUNT_FILE'] = 'x'
        self.token_push()
        with mock.patch.object(fcm, 'configurat', return_value=True), \
                mock.patch.object(fcm, 'trimite_date', return_value={'trimise': 1, 'erori': [], 'nregistrate': []}) as t:
            r = self.scrie_asistent(tip='intrebare', optiuni=OPTIUNI, push={'prioritate': 'urgent'})
            self.assertTrue(asistent.asteapta_push(5))                 # trimiterea e in firul de fundal (v1.9)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual(t.call_args[0][1]['tip'], 'intrebare')


# --------------------------------------------------------------------------- v1.4: raspunsurile rapide

class SugestiiV14(Baza):

    def test_raspuns_si_info_cu_sugestii_se_intorc_fara_spatii(self):
        for tip in ('raspuns', 'info'):
            with self.subTest(tip=tip):
                r = self.scrie_asistent(tip=tip, sugestii=['  Da, pornește  ', 'Mai târziu'])
                self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        fir = self.vedere()['fir']
        self.assertEqual([m['sugestii'] for m in fir], [['Da, pornește', 'Mai târziu']] * 2)

    def test_fara_sugestii_lista_e_goala_si_null_e_ca_lipsa(self):
        self.assertEqual(self.scrie_asistent(tip='raspuns').status_code, 201)
        self.assertEqual(self.scrie_asistent(tip='raspuns', sugestii=None).status_code, 201)
        self.assertEqual(self.scrie_ion('Salut').status_code, 201)
        self.assertEqual([m['sugestii'] for m in self.vedere()['fir']], [[], [], []])

    def test_mesajele_vechi_fara_camp_dau_lista_goala(self):
        self.scrie_randuri('fir.jsonl', [{'id': 'm_0000a1', 'ts': '2026-11-20T10:00:00Z', 'cine': 'asistent', 'tip': 'raspuns',
                              'text': 'vechi'}])
        self.assertEqual(self.vedere()['fir'][0]['sugestii'], [])

    def test_limitele_trec(self):
        trei = ['a' * 40, 'b', 'c']
        r = self.scrie_asistent(tip='raspuns', sugestii=trei)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual(self.vedere()['fir'][0]['sugestii'], trei)

    def test_validarea(self):
        for sugestii, cale in (
                ([], 'corpul.sugestii'), ('Da', 'corpul.sugestii'), (['a', 'b', 'c', 'd'], 'corpul.sugestii'),
                ([3], 'corpul.sugestii[0]'), (['  '], 'corpul.sugestii[0]'), (['a' * 41], 'corpul.sugestii[0]'),
                (['a\nb'], 'corpul.sugestii[0]'), (['Da', 'da '], 'corpul.sugestii[1]'), ([{'id': 'x'}], 'corpul.sugestii[0]')):
            with self.subTest(sugestii=sugestii):
                r = self.scrie_asistent(tip='raspuns', sugestii=sugestii)
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn(cale, r.get_json()['error'])
        self.assertEqual(self.randuri('fir.jsonl'), [])

    def test_sugestii_doar_la_raspuns_si_info(self):
        for tip in ('brief', 'alerta', 'lucreaza', 'rezultat'):
            with self.subTest(tip=tip):
                r = self.scrie_asistent(tip=tip, sugestii=['Da'])
                self.assertEqual(r.status_code, 400)
                self.assertIn('corpul.sugestii', r.get_json()['error'])
        r = self.scrie_asistent(tip='intrebare', optiuni=OPTIUNI, sugestii=['Da'])
        self.assertEqual(r.status_code, 400)
        self.assertIn('corpul.sugestii', r.get_json()['error'])

    def test_mesajul_lui_ion_nu_poarta_sugestii(self):
        r = self.scrie_ion('Salut', sugestii=['Da'])
        self.assertEqual(r.status_code, 400)

    def test_apasarea_e_un_mesaj_obisnuit_cu_raspuns_la(self):
        mid = self.scrie_asistent(tip='raspuns', sugestii=['Da, pornește']).get_json()['id']
        r = self.scrie_ion('Da, pornește', raspuns_la=mid)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        ion = self.vedere()['fir'][1]
        self.assertEqual((ion['cine'], ion['text'], ion['raspuns_la'], ion['alegere']), ('ion', 'Da, pornește', mid, None))
        self.assertEqual([m['text'] for m in self.noi()], ['Da, pornește'])



# --------------------------------------------------------------------------- v1.31: pastila-actiune (miscarea lui Torq, planșa 5)

class ActiunePropusaV131(Baza):

    def test_eticheta_e_una_dintre_sugestii_si_ia_textul_ei(self):
        r = self.scrie_asistent(tip='raspuns', sugestii=['Trimite', 'Nu'], actiune_propusa=' trimite ')
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        m = self.vedere()['fir'][0]
        self.assertEqual((m['sugestii'], m['actiune_propusa']), (['Trimite', 'Nu'], 'Trimite'))
        self.assertEqual(self.randuri('fir.jsonl')[0]['actiune_propusa'], 'Trimite')

    def test_fara_ea_cheia_lipseste_din_vedere(self):
        self.assertEqual(self.scrie_asistent(tip='raspuns', sugestii=['Da']).status_code, 201)
        self.assertEqual(self.scrie_asistent(tip='info', actiune_propusa=None).status_code, 201)
        self.assertEqual([('actiune_propusa' in m) for m in self.vedere()['fir']], [False, False])
        self.assertTrue(all('actiune_propusa' not in r for r in self.randuri('fir.jsonl')))

    def test_validarea(self):
        for kw in ({'sugestii': ['Da', 'Nu'], 'actiune_propusa': 'Trimite'}, {'actiune_propusa': 'Trimite'},
                   {'sugestii': ['Trimite'], 'actiune_propusa': '  '}, {'sugestii': ['Trimite'], 'actiune_propusa': ['Trimite']}):
            with self.subTest(kw=kw):
                r = self.scrie_asistent(tip='raspuns', **kw)
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn('corpul.actiune_propusa', r.get_json()['error'])
        r = self.scrie_asistent(tip='rezultat', actiune_propusa='Trimite')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.randuri('fir.jsonl'), [])

    def test_capabilitatea_e_anuntata(self):
        self.assertIn('actiune-propusa', asistent.CAPABILITATI)

# --------------------------------------------------------------------------- v1.5: mesajul `lucreaza` se actualizeaza pe loc

class EditareV15(Baza):
    """`PUT /api/asistent/fir/<id>` {text, titlu?}: asistentul tine UN mesaj `lucreaza` pe lucrare si il rescrie pe loc;
    rezultatul ramane mesaj nou. `actualizat` apare pe fiecare mesaj (null cat n-a fost editat)."""

    def lucreaza(self, text='Asteapta pe PC job, offline de la 19:44', **camp):
        r = self.scrie_asistent(tip='lucreaza', text=text, **camp)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['id']

    def edit(self, id_, corp, token=FULL):
        return self.client.put('/api/asistent/fir/%s' % id_, json=corp, headers=self.h(token))

    def mesaj(self, id_):
        return next(m for m in self.vedere()['fir'] if m['id'] == id_)

    # ----- efectul

    def test_inlocuieste_textul_si_pune_actualizat(self):
        id_ = self.lucreaza(titlu='Lucrarea X')
        ts = self.mesaj(id_)['ts']
        self.acum = ACUM + timedelta(minutes=12, seconds=5)
        r = self.edit(id_, {'text': 'Lucreaza pe IONPC din 21:40, minutul 12: pasul 3'})
        self.assertEqual((r.status_code, r.get_json()), (200, {'ok': True, 'id': id_, 'actualizat': '2026-11-22T08:12:05Z'}))
        m = self.mesaj(id_)
        self.assertEqual((m['text'], m['actualizat'], m['ts'], m['titlu']),
                         ('Lucreaza pe IONPC din 21:40, minutul 12: pasul 3', '2026-11-22T08:12:05Z', ts, 'Lucrarea X'))
        self.assertEqual(len(self.randuri('fir.jsonl')), 1, 'se rescrie pe loc, nu se adauga')

    def test_actualizat_avanseaza_la_fiecare_text_nou_si_ordinea_firului_ramane(self):
        a = self.lucreaza('a')
        b = self.scrie_asistent(tip='info', text='intre').get_json()['id']
        for minute, text in ((1, 'unu'), (2, 'doi'), (3, 'trei')):
            self.acum = ACUM + timedelta(minutes=minute)
            self.assertEqual(self.edit(a, {'text': text}).status_code, 200)
        fir = self.vedere()['fir']
        self.assertEqual([(m['id'], m['text']) for m in fir], [(a, 'trei'), (b, 'intre')])
        self.assertEqual((fir[0]['actualizat'], fir[1]['actualizat']), ('2026-11-22T08:03:00Z', None))

    def test_textul_se_stocheaza_fara_spatiile_de_la_capete(self):
        id_ = self.lucreaza()
        self.assertEqual(self.edit(id_, {'text': '  \n pas ăîșț \U0001F600 \t '}).status_code, 200)
        self.assertEqual(self.mesaj(id_)['text'], 'pas ăîșț \U0001F600')

    def test_titlu_lipsa_ramane_titlu_nou_se_pune_null_il_sterge(self):
        id_ = self.lucreaza(titlu='Vechi')
        self.edit(id_, {'text': 'a'})
        self.assertEqual(self.mesaj(id_)['titlu'], 'Vechi', 'fara cheie, titlul nu se atinge')
        self.edit(id_, {'text': 'b', 'titlu': '  Nou ț  '})
        self.assertEqual(self.mesaj(id_)['titlu'], 'Nou ț')
        self.edit(id_, {'text': 'c', 'titlu': None})
        m = self.mesaj(id_)
        self.assertEqual((m['titlu'], m['text']), (None, 'c'))
        self.assertIsNone(self.randuri('fir.jsonl')[0]['titlu'])

    def test_nu_atinge_nimic_altceva_din_mesaj_nici_detalii_nici_celelalte_mesaje(self):
        id_ = self.lucreaza(item_id='claude:t1', butoane=['claude'], masina='ionpc', detalii='# Jurnal')
        alt = self.scrie_asistent(tip='rezultat', text='altul').get_json()['id']
        inainte = {m['id']: dict(m) for m in self.vedere()['fir']}
        self.acum = ACUM + timedelta(minutes=5)
        self.edit(id_, {'text': 'nou'})
        dupa = {m['id']: m for m in self.vedere()['fir']}
        self.assertEqual(dupa[alt], inainte[alt])
        schimbate = {k for k in dupa[id_] if dupa[id_][k] != inainte[id_][k]}
        self.assertEqual(schimbate, {'text', 'actualizat', 'rev'})
        self.assertEqual(self.fisier('detalii/%s.md' % id_), b'# Jurnal')
        self.assertTrue(dupa[id_]['are_detalii'])

    def test_fara_push_niciodata(self):
        id_ = self.lucreaza()
        with mock.patch.object(fcm, 'trimite_date') as trimite, mock.patch.object(asistent, '_trimite_push') as push:
            r = self.edit(id_, {'text': 'altul'})
        self.assertEqual(r.status_code, 200)
        trimite.assert_not_called()
        push.assert_not_called()
        self.assertEqual(sorted(r.get_json()), ['actualizat', 'id', 'ok'], 'raspunsul nu poarta `push`')
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'push.json')))

    def test_scrierea_e_o_singura_tranzactie_scurta_fara_blocarea_pe_fisier(self):
        id_ = self.lucreaza()
        with mock.patch.object(asistent_fir, 'scrie', wraps=asistent_fir.scrie) as scrie, \
                mock.patch.object(asistent, '_blocat', wraps=asistent._blocat) as blocat:
            self.assertEqual(self.edit(id_, {'text': 'x'}).status_code, 200)
        self.assertEqual((scrie.call_count, blocat.call_count), (1, 0), 'firul nu mai trece prin blocarea globala pe fisier')

    # ----- idempotenta si textul identic

    def test_aceeasi_cerere_de_doua_ori_lasa_acelasi_text_si_nu_rescrie_firul(self):
        id_ = self.lucreaza()
        self.acum = ACUM + timedelta(minutes=1)
        prima = self.edit(id_, {'text': 'acelasi'}).get_json()
        fisier = self.fisier('fir.jsonl')
        self.acum = ACUM + timedelta(minutes=9)
        a_doua = self.edit(id_, {'text': 'acelasi'})
        self.assertEqual((a_doua.status_code, a_doua.get_json()), (200, prima))
        self.assertEqual(self.fisier('fir.jsonl'), fisier, 'text identic: firul nu se rescrie')
        self.assertEqual(self.mesaj(id_)['actualizat'], '2026-11-22T08:01:00Z')

    def test_text_identic_cu_titlu_schimbat_se_scrie_iar_cu_titlu_identic_nu(self):
        id_ = self.lucreaza('t', titlu='A')
        self.acum = ACUM + timedelta(minutes=1)
        self.edit(id_, {'text': 't', 'titlu': 'B'})
        self.assertEqual((self.mesaj(id_)['titlu'], self.mesaj(id_)['actualizat']), ('B', '2026-11-22T08:01:00Z'))
        self.acum = ACUM + timedelta(minutes=2)
        self.edit(id_, {'text': 't', 'titlu': 'B'})
        self.assertEqual(self.mesaj(id_)['actualizat'], '2026-11-22T08:01:00Z')
        self.edit(id_, {'text': '  t  '})
        self.assertEqual(self.mesaj(id_)['actualizat'], '2026-11-22T08:01:00Z', 'compararea se face dupa strip')

    def test_text_identic_pe_un_mesaj_needitat_intoarce_actualizat_null_si_nu_scrie(self):
        id_ = self.lucreaza('la fel')
        fisier = self.fisier('fir.jsonl')
        r = self.edit(id_, {'text': 'la fel'})
        self.assertEqual((r.status_code, r.get_json()), (200, {'ok': True, 'id': id_, 'actualizat': None}))
        self.assertEqual(self.fisier('fir.jsonl'), fisier)
        self.assertIsNone(self.mesaj(id_)['actualizat'])

    # ----- actualizat in GET si fir/noi

    def test_actualizat_e_null_pe_mesajele_needitate_vechi_si_ale_lui_ion(self):
        self.scrie_randuri('fir.jsonl', [{'id': 'm_0000a1', 'ts': '2026-11-20T10:00:00Z', 'cine': 'asistent', 'tip': 'lucreaza',
                                          'text': 'vechi'}])
        self.scrie_asistent(tip='info')
        self.scrie_ion('Salut')
        self.assertEqual([m['actualizat'] for m in self.vedere()['fir']], [None, None, None])
        self.assertEqual([m['actualizat'] for m in self.noi()], [None])

    def test_actualizat_apare_in_get_pentru_sesiune_dispozitiv_si_masina(self):
        id_ = self.lucreaza()
        self.edit(id_, {'text': 'x'})
        for token in (DEVICE, FULL):
            with self.subTest(token=token):
                self.assertEqual(self.mesaj_cu(token, id_)['actualizat'], '2026-11-22T08:00:00Z')
        self.login()
        r = self.client.get('/api/asistent')
        self.assertEqual(next(m for m in r.get_json()['fir'] if m['id'] == id_)['actualizat'], '2026-11-22T08:00:00Z')

    def mesaj_cu(self, token, id_):
        return next(m for m in self.vedere(token)['fir'] if m['id'] == id_)

    # ----- validare

    def test_text_invalid_da_400_cu_calea_si_pastreaza_mesajul(self):
        id_ = self.lucreaza('vechi')
        fisier = self.fisier('fir.jsonl')
        cazuri = (('lipsa', {}, 'corpul.text'), ('numar', {'text': 5}, 'corpul.text'), ('null', {'text': None}, 'corpul.text'),
                  ('lista', {'text': ['a']}, 'corpul.text'), ('gol', {'text': ''}, 'corpul.text'),
                  ('spatii', {'text': ' \n\t '}, 'corpul.text'), ('2001', {'text': 'a' * 2001}, 'corpul.text'),
                  ('2001 cu spatii', {'text': ' ' + 'a' * 2001}, 'corpul.text'),
                  ('camp necunoscut', {'text': 'x', 'alt': 1}, 'corpul.alt'),
                  ('detalii nu se editeaza aici', {'text': 'x', 'detalii': 'y'}, 'corpul.detalii'),
                  ('tip nu se schimba', {'text': 'x', 'tip': 'rezultat'}, 'corpul.tip'),
                  ('titlu numar', {'text': 'x', 'titlu': 7}, 'corpul.titlu'), ('titlu gol', {'text': 'x', 'titlu': ''}, 'corpul.titlu'),
                  ('titlu spatii', {'text': 'x', 'titlu': '  '}, 'corpul.titlu'),
                  ('titlu 141', {'text': 'x', 'titlu': 't' * 141}, 'corpul.titlu'),
                  ('titlu lista', {'text': 'x', 'titlu': ['a']}, 'corpul.titlu'), ('corp lista', ['x'], 'corpul'))
        for nume, corp, cale in cazuri:
            with self.subTest(nume):
                r = self.edit(id_, corp)
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn(cale, r.get_json()['error'])
        self.assertEqual(self.fisier('fir.jsonl'), fisier)

    def test_surogat_si_json_invalid_dau_400(self):
        id_ = self.lucreaza('vechi')
        for corp in ('{"text": "a\\ud83db"}', '{"text": "x", "titlu": "a\\ud83db"}'):
            with self.subTest(corp=corp):
                r = self.client.put('/api/asistent/fir/%s' % id_, data=corp, content_type='application/json', headers=self.h(FULL))
                self.assertEqual(r.status_code, 400)
                self.assertIn('corpul.', r.get_json()['error'])
        r = self.client.put('/api/asistent/fir/%s' % id_, data='nu e json', content_type='application/json', headers=self.h(FULL))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.mesaj(id_)['text'], 'vechi')

    def test_limitele_trec(self):
        id_ = self.lucreaza()
        for text in ('a', 'a' * 2000, ' \n' + 'b' * 2000 + '\t ', 'ț' * 2000):
            with self.subTest(len=len(text)):
                self.assertEqual(self.edit(id_, {'text': text}).status_code, 200)
                self.assertEqual(self.mesaj(id_)['text'], text.strip())
        self.assertEqual(self.edit(id_, {'text': 'x', 'titlu': 't' * 140}).status_code, 200)
        self.assertEqual(len(self.mesaj(id_)['titlu']), 140)

    def test_corpul_peste_32_kb_da_413(self):
        id_ = self.lucreaza('vechi')
        r = self.client.put('/api/asistent/fir/%s' % id_, data=b'{"text": "' + b'a' * (33 * 1024) + b'"}',
                            content_type='application/json', headers=self.h(FULL))
        self.assertEqual(r.status_code, 413)
        self.assertEqual(self.mesaj(id_)['text'], 'vechi')

    # ----- ce se poate edita

    def test_doar_mesajele_asistentului_de_tip_lucreaza(self):
        ion = self.scrie_ion().get_json()['id']
        self.assertEqual(self.edit(ion, {'text': 'x'}).status_code, 409)
        for tip, extra in (('brief', {}), ('alerta', {}), ('raspuns', {}), ('rezultat', {}), ('info', {}),
                           ('intrebare', {'optiuni': OPTIUNI}), ('asteapta', {'optiuni': OPTIUNI})):
            with self.subTest(tip=tip):
                id_ = self.scrie_asistent(tip=tip, text='original', **extra).get_json()['id']
                r = self.edit(id_, {'text': 'x'})
                self.assertEqual(r.status_code, 409, r.get_data(as_text=True))
                self.assertEqual(self.mesaj(id_)['text'], 'original')
        self.assertEqual(self.mesaj(ion)['text'], 'Fa-mi un rezumat')
        self.assertTrue(all(m['actualizat'] is None for m in self.vedere()['fir']))

    def test_un_corp_invalid_pe_alt_tip_da_400_nu_409(self):
        id_ = self.scrie_asistent(tip='rezultat').get_json()['id']
        self.assertEqual(self.edit(id_, {'text': ''}).status_code, 400)

    def test_mesaj_necunoscut_404(self):
        self.lucreaza()
        for id_ in ('m_abcdef', 'm_' + 'a' * 16):
            with self.subTest(id_=id_):
                self.assertEqual(self.edit(id_, {'text': 'x'}).status_code, 404)

    def test_mesajul_scos_din_fir_la_plafon_da_404(self):
        id_ = self.lucreaza()                                      # mesajul `lucreaza` sta in `lucru` (plafon 300, v1.14)
        self.assertEqual(self.edit(id_, {'text': 'inainte'}).status_code, 200)
        randuri = self.randuri('fir.jsonl') + [{'id': 'm_%06x' % (i + 100), 'ts': '2026-11-21T07:00:00Z', 'cine': 'asistent',
                                               'tip': 'info', 'text': 'x', 'stare': None, 'loc': 'lucru'} for i in range(299)]
        self.scrie_randuri('fir.jsonl', randuri)
        self.assertEqual(self.scrie_asistent(tip='info', text='scoate cel mai vechi', loc='lucru').status_code, 201)
        self.assertNotIn(id_, [m['id'] for m in self.vedere()['fir']])
        self.assertEqual(self.edit(id_, {'text': 'dupa'}).status_code, 404)

    ID_RELE = ('..', '%2e%2e', 'm_abcdef%2f..%2f..%2fregistru', 'm_abcdef%5c..', 'm_abcdef%00', 'm_abcde', 'm_' + 'a' * 17,
               'M_ABCDEF', 'm_abcdeg', 'm_abcdef.md', ' m_abcdef', 'registru.json', 'noi', 'm_abcdef/..')

    def test_id_invalid_da_404_si_nu_scrie_nimic(self):
        self.lucreaza()
        lista, fir = self.lista_dir(), self.fisier('fir.jsonl')
        for id_ in self.ID_RELE:
            with self.subTest(id_=id_):
                r = self.client.put('/api/asistent/fir/%s' % id_, json={'text': 'x'}, headers=self.h(FULL))
                self.assertEqual(r.status_code, 404, r.get_data(as_text=True))
        self.assertEqual((self.lista_dir(), self.fisier('fir.jsonl')), (lista, fir))

    # ----- acces

    def test_acces(self):
        id_ = self.lucreaza('vechi')
        self.assertEqual(self.edit(id_, {'text': 'x'}, token=DEVICE).status_code, 403)
        self.assertEqual(self.edit(id_, {'text': 'x'}, token=None).status_code, 401)
        self.assertEqual(self.edit(id_, {'text': 'x'}, token='gresit').status_code, 401)
        self.assertEqual(self.mesaj(id_)['text'], 'vechi')

    def test_cu_sesiune_trece(self):
        id_ = self.lucreaza()
        self.login()
        self.client.get('/api/asistent')
        csrf = {'X-CSRF-Token': self.client.get_cookie('csrf_token').value}
        r = self.client.put('/api/asistent/fir/%s' % id_, json={'text': 'din sesiune'}, headers=csrf)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(self.mesaj(id_)['text'], 'din sesiune')

    # ----- disc

    def test_eroare_de_disc_da_500_si_pastreaza_mesajul(self):
        id_ = self.lucreaza('vechi')
        fisier = self.fisier('fir.jsonl')
        with self.comit_pica():
            self.assertEqual(self.edit(id_, {'text': 'nou'}).status_code, 500)
        self.assertEqual(self.fisier('fir.jsonl'), fisier)
        with self.baza_pica():
            self.assertEqual(self.edit(id_, {'text': 'nou'}).status_code, 500)
        self.assertEqual(self.fisier('fir.jsonl'), fisier)


# --------------------------------------------------------------------------- v1.1: raspunsul la intrebare

class RaspunsLaIntrebare(Baza):

    def intreaba(self, tip='intrebare', optiuni=OPTIUNI, **camp):
        r = self.scrie_asistent(tip=tip, text='Unde sa rulez?', optiuni=optiuni, **camp)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['id']

    def raspunde(self, q, alegere='pc-job', text='PC job', token=DEVICE, **camp):
        return self.client.post('/api/asistent/fir', json=dict({'text': text, 'raspuns_la': q, 'alegere': alegere}, **camp),
                                headers=self.h(token))

    def mesaj(self, id_):
        return next(m for m in self.vedere()['fir'] if m['id'] == id_)

    def test_raspunsul_se_pune_pe_intrebare_si_mesajul_intra_in_coada(self):
        q = self.intreaba()
        self.acum += timedelta(seconds=30)
        r = self.raspunde(q)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual(list(r.get_json()), ['id'])
        self.assertEqual(self.mesaj(q)['raspuns'], {'optiune': 'pc-job', 'ts': '2026-11-22T08:00:30Z'})
        ion = self.noi()
        self.assertEqual(len(ion), 1)
        self.assertEqual((ion[0]['id'], ion[0]['text'], ion[0]['stare'], ion[0]['raspuns_la'], ion[0]['alegere']),
                         (r.get_json()['id'], 'PC job', 'nou', q, 'pc-job'))
        self.assertEqual(ion[0]['ts'], self.mesaj(q)['raspuns']['ts'], 'aceeasi scriere, acelasi moment')

    def test_a_doua_alegere_da_409_si_nu_schimba_nimic(self):
        q = self.intreaba()
        self.assertEqual(self.raspunde(q).status_code, 201)
        inainte = self.fisier('fir.jsonl')
        for alegere in ('pc-job', 'ionpc'):
            with self.subTest(alegere=alegere):
                r = self.raspunde(q, alegere)
                self.assertEqual(r.status_code, 409, r.get_data(as_text=True))
        self.assertEqual(self.fisier('fir.jsonl'), inainte, 'nici raspunsul, nici mesajul al doilea nu s-au scris')
        self.assertEqual(len(self.noi()), 1)

    def test_asteapta_se_raspunde_la_fel(self):
        q = self.intreaba('asteapta', [{'id': 'server', 'eticheta': 'Run on Server instead'},
                                       {'id': 'anuleaza', 'eticheta': 'Cancel'}])
        self.assertEqual(self.raspunde(q, 'anuleaza', 'Cancel').status_code, 201)
        self.assertEqual(self.mesaj(q)['raspuns']['optiune'], 'anuleaza')

    def test_alegere_straina_de_optiuni_da_400_si_intrebarea_ramane_deschisa(self):
        q = self.intreaba()
        inainte = self.fisier('fir.jsonl')
        r = self.raspunde(q, 'server')
        self.assertEqual(r.status_code, 400)
        self.assertIn('corpul.alegere', r.get_json()['error'])
        self.assertEqual(self.fisier('fir.jsonl'), inainte)
        self.assertEqual(self.raspunde(q).status_code, 201, 'dupa o alegere gresita se poate raspunde bine')

    def test_intrebare_necunoscuta_404(self):
        self.assertEqual(self.raspunde('m_ffffff').status_code, 404)
        self.assertEqual(self.randuri('fir.jsonl'), [])

    def test_mesaj_care_nu_e_intrebare_da_409(self):
        info = self.scrie_asistent(tip='info').get_json()['id']
        ion = self.scrie_ion('un mesaj').get_json()['id']
        for tinta in (info, ion):
            with self.subTest(tinta=tinta):
                self.assertEqual(self.raspunde(tinta).status_code, 409)
        self.assertEqual(len(self.randuri('fir.jsonl')), 2)

    def test_un_mesaj_al_lui_ion_cu_optiuni_stocate_nu_devine_intrebare(self):
        self.scrie_randuri('fir.jsonl', [{'id': 'm_000001', 'ts': '2026-11-22T07:00:00Z', 'cine': 'ion', 'tip': 'intrebare',
                                          'text': 'x', 'optiuni': OPTIUNI, 'stare': 'nou'}])
        self.assertEqual(self.raspunde('m_000001').status_code, 409)

    def test_raspuns_la_fara_alegere_ramane_un_reply_obisnuit(self):
        q = self.intreaba()
        r = self.scrie_ion('Altceva', raspuns_la=q)
        self.assertEqual(r.status_code, 201)
        self.assertIsNone(self.mesaj(q)['raspuns'], 'fara `alegere` intrebarea ramane deschisa')

    def test_aceleasi_campuri_ref_si_tinta_merg_si_la_raspuns(self):
        q = self.intreaba()
        self.assertEqual(self.raspunde(q, ref=REF, tinta='pc-job').status_code, 201)
        m = self.noi()[0]
        self.assertEqual((m['ref'], m['tinta'], m['alegere']), (REF, 'pc-job', 'pc-job'))

    def test_limita_de_30_pe_ora_nu_scrie_nici_raspunsul_pe_intrebare(self):
        q = self.intreaba()
        for i in range(30):
            self.acum = ACUM + timedelta(seconds=i)
            self.assertEqual(self.scrie_ion('mesaj %d' % i).status_code, 201)
        self.acum = ACUM + timedelta(seconds=30)
        r = self.raspunde(q)
        self.assertEqual(r.status_code, 429)
        self.assertIsNone(self.mesaj(q)['raspuns'], 'un 429 nu lasa raspunsul pe jumatate scris')
        self.acum = ACUM + timedelta(hours=1, seconds=1)
        self.assertEqual(self.raspunde(q).status_code, 201)

    def test_o_scriere_esuata_nu_lasa_raspunsul_pe_jumatate(self):
        """Mesajul lui Ion si `raspuns` sunt scrise intr-o singura tranzactie: daca COMMIT-ul pica, niciuna nu exista; daca reuseste,
        exista amandoua."""
        q = self.intreaba()
        inainte = self.fisier('fir.jsonl')
        with self.comit_pica() as inchide:
            r = self.raspunde(q)
        self.assertEqual(r.status_code, 500)
        self.assertEqual(inchide.call_count, 1)
        self.assertEqual(self.fisier('fir.jsonl'), inainte)
        self.assertEqual(self.noi(), [])
        self.assertEqual(self.raspunde(q).status_code, 201)
        randuri = self.randuri('fir.jsonl')
        self.assertEqual(sum(1 for r in randuri if r.get('raspuns')), 1)
        self.assertEqual(sum(1 for r in randuri if r.get('alegere') == 'pc-job'), 1)

    def test_o_singura_scriere_pe_raspuns(self):
        q = self.intreaba()
        with mock.patch.object(asistent_fir, 'scrie', wraps=asistent_fir.scrie) as scrie:
            self.assertEqual(self.raspunde(q).status_code, 201)
        self.assertEqual(scrie.call_count, 1, 'intrebarea si mesajul lui Ion intr-o singura tranzactie')

    def umple(self, n, deschise=()):
        """Fir cu `n` mesaje ale asistentului, terminate; primele sunt `deschise` (randuri deja facute)."""
        randuri = list(deschise)
        randuri += [{'id': 'm_%06x' % (i + 100), 'ts': '2026-11-21T07:00:00Z', 'cine': 'asistent', 'tip': 'info',
                     'text': 'x', 'stare': None, 'loc': 'chat'} for i in range(n - len(randuri))]
        self.scrie_randuri('fir.jsonl', randuri)

    def intrebare_veche(self, id_='m_000001', **camp):
        return dict({'id': id_, 'ts': '2026-11-21T06:00:00Z', 'cine': 'asistent', 'tip': 'intrebare', 'text': 'Unde?',
                     'optiuni': OPTIUNI, 'stare': None, 'loc': 'chat'}, **camp)       # `asteapta` fara legaturi ar fi `lucru` (v1.14): aici toate stau in chat, ca sa umple plafonul lui

    def test_la_plafon_intrebarea_fara_raspuns_nu_cade(self):
        for tip in ('intrebare', 'asteapta'):
            with self.subTest(tip=tip):
                self.umple(500, [self.intrebare_veche(tip=tip)])
                self.assertEqual(self.scrie_asistent(text='nou', loc='chat').status_code, 201)
                randuri = self.randuri('fir.jsonl')
                self.assertEqual(len(randuri), 500)
                self.assertEqual(randuri[0]['id'], 'm_000001', 'intrebarea deschisa a ramas prima')
                self.assertNotIn('m_000064', [r['id'] for r in randuri], 'a cazut cel mai vechi mesaj terminat')

    def test_la_plafon_intrebarea_cu_raspuns_cade_ca_orice_mesaj_terminat(self):
        self.umple(500, [self.intrebare_veche(raspuns={'optiune': 'pc-job', 'ts': '2026-11-21T06:01:00Z'})])
        self.assertEqual(self.scrie_asistent(text='nou', loc='chat').status_code, 201)
        self.assertNotIn('m_000001', [r['id'] for r in self.randuri('fir.jsonl')])

    def test_la_plafon_raspunsul_gaseste_intrebarea_si_o_pastreaza(self):
        """Raspunsul la o intrebare veche, cu firul plin, nu da 404 si nu scoate intrebarea din fir in aceeasi scriere."""
        self.umple(500, [self.intrebare_veche()])
        r = self.raspunde('m_000001')
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        randuri = self.randuri('fir.jsonl')
        self.assertEqual(len(randuri), 500)
        self.assertEqual(randuri[0]['id'], 'm_000001')
        self.assertEqual(randuri[0]['raspuns']['optiune'], 'pc-job')
        self.assertEqual(randuri[-1]['alegere'], 'pc-job')
        self.assertEqual(self.raspunde('m_000001').status_code, 409, 'a doua oara 409, nu 404')

    def test_la_plafon_doar_cu_intrebari_deschise_cade_cea_mai_veche(self):
        self.umple(500, [self.intrebare_veche('m_%06x' % i) for i in range(1, 501)])
        self.assertEqual(self.scrie_asistent(text='nou', loc='chat').status_code, 201)
        randuri = self.randuri('fir.jsonl')
        self.assertEqual((len(randuri), randuri[0]['id'], randuri[-1]['text']), (500, 'm_000002', 'nou'))

    def test_doua_raspunsuri_deodata_unul_castiga(self):
        """Doua cereri simultane (doi workeri sau un dublu-tap): exact una trece, cealalta 409."""
        import threading
        q = self.intreaba()
        coduri = []

        def trimite(alegere):
            with self.app_module.app.test_client() as c:
                r = c.post('/api/asistent/fir', json={'text': alegere, 'raspuns_la': q, 'alegere': alegere},
                           headers=self.h(DEVICE))
                coduri.append(r.status_code)
        fire = [threading.Thread(target=trimite, args=(a,)) for a in ('pc-job', 'ionpc')]
        for f in fire:
            f.start()
        for f in fire:
            f.join()
        self.assertEqual(sorted(coduri), [201, 409])
        self.assertEqual(len(self.noi()), 1)
        self.assertEqual(self.noi()[0]['alegere'], self.mesaj(q)['raspuns']['optiune'])


# --------------------------------------------------------------------------- v1.1: prezenta

class Prezenta(Baza):

    def raporteaza(self, masina='pc-job', token=FULL, **corp):
        corp = dict({'activ': True, 'idle_s': 30}, **corp)
        return self.client.put('/api/asistent/prezenta/%s' % masina, json=corp, headers=self.h(token))

    def masini(self):
        return {m['id']: m for m in self.vedere()['masini']}

    def test_raportarea_se_scrie_atomic_cu_ultima_pusa_de_server(self):
        r = self.raporteaza('pc-job', versiune='1.2.3')
        self.assertEqual((r.status_code, r.get_json()), (200, {'ok': True, 'masina': 'pc-job'}))
        self.assertEqual(json.loads(self.fisier('prezenta.json')),
                         {'masini': {'pc-job': {'ultima': '2026-11-22T08:00:00Z', 'activ': True, 'idle_s': 30,
                                                'versiune': '1.2.3'}}})
        self.assertEqual(sorted(os.listdir(self.dir)), ['asistent.lock', 'prezenta.json'], 'niciun .tmp ramas')

    def test_o_raportare_nu_o_sterge_pe_a_celorlalte(self):
        self.raporteaza('server')
        self.raporteaza('ionpc')
        self.assertEqual(sorted(json.loads(self.fisier('prezenta.json'))['masini']), ['ionpc', 'server'])

    def test_aceeasi_cerere_de_doua_ori_lasa_aceeasi_stare(self):
        self.raporteaza()
        prima = self.fisier('prezenta.json')
        self.assertEqual(self.raporteaza().status_code, 200)
        self.assertEqual(self.fisier('prezenta.json'), prima)
        self.acum += timedelta(seconds=60)
        self.raporteaza()
        self.assertEqual(json.loads(self.fisier('prezenta.json'))['masini']['pc-job']['ultima'], '2026-11-22T08:01:00Z')

    def test_dispozitivul_403_masina_necunoscuta_404_fara_token_401(self):
        r = self.raporteaza(token=DEVICE)
        self.assertEqual(r.status_code, 403)
        self.assertIn('dispozitiv', r.get_json()['error'])
        r = self.client.put('/api/asistent/prezenta/pc-job', json={'activ': True, 'idle_s': 0})
        self.assertEqual(r.status_code, 401)
        r = self.client.put('/api/asistent/prezenta/pc-job', json={'activ': True, 'idle_s': 0}, headers=self.h('gresit'))
        self.assertEqual(r.status_code, 401)
        for masina in ('laptop', 'PC-JOB', 'auto', 'intreaba', '0'):
            with self.subTest(masina=masina):
                self.assertEqual(self.raporteaza(masina).status_code, 404)
        self.assertEqual(self.raporteaza('laptop', token=DEVICE).status_code, 403, 'tokenul de dispozitiv e refuzat inainte')
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'prezenta.json')))

    def test_sesiunea_poate_raporta(self):
        self.login()
        csrf = {'X-CSRF-Token': self.client.get_cookie('csrf_token').value}
        r = self.client.put('/api/asistent/prezenta/ionpc', json={'activ': False, 'idle_s': 5}, headers=csrf)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

    def test_validarea_corpului_cu_calea_campului(self):
        for corp, cale in (
                ({}, 'corpul.activ'), ({'idle_s': 1}, 'corpul.activ'), ({'activ': 'da', 'idle_s': 1}, 'corpul.activ'),
                ({'activ': 1, 'idle_s': 1}, 'corpul.activ'), ({'activ': None, 'idle_s': 1}, 'corpul.activ'),
                ({'activ': True}, 'corpul.idle_s'), ({'activ': True, 'idle_s': -1}, 'corpul.idle_s'),
                ({'activ': True, 'idle_s': -0.5}, 'corpul.idle_s'), ({'activ': True, 'idle_s': '5'}, 'corpul.idle_s'),
                ({'activ': True, 'idle_s': 1e30}, 'corpul.idle_s'), ({'activ': True, 'idle_s': [1]}, 'corpul.idle_s'),
                ({'activ': True, 'idle_s': True}, 'corpul.idle_s'), ({'activ': True, 'idle_s': None}, 'corpul.idle_s'),
                ({'activ': True, 'idle_s': 10 ** 9 + 1}, 'corpul.idle_s'),
                ({'activ': True, 'idle_s': 1, 'versiune': 'v' * 41}, 'corpul.versiune'),
                ({'activ': True, 'idle_s': 1, 'versiune': ''}, 'corpul.versiune'),
                ({'activ': True, 'idle_s': 1, 'versiune': 3}, 'corpul.versiune'),
                ({'activ': True, 'idle_s': 1, 'versiune': '  '}, 'corpul.versiune'),
                ({'activ': True, 'idle_s': 1, 'x': 1}, 'corpul.x'), ({'activ': True, 'idle_s': 1, 'ultima': 'x'}, 'corpul.ultima')):
            with self.subTest(corp=corp):
                r = self.client.put('/api/asistent/prezenta/server', json=corp, headers=self.h())
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn(cale, r.get_json()['error'])
        for corp in ([], 'x', None, 5):
            with self.subTest(corp=corp):
                self.assertEqual(self.client.put('/api/asistent/prezenta/server', json=corp, headers=self.h()).status_code, 400)
        r = self.client.put('/api/asistent/prezenta/server', data='nu e json', headers=self.h())
        self.assertEqual(r.status_code, 400)
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'prezenta.json')))

    def test_idle_s_float_se_rotunjeste_in_jos(self):
        for trimis, stocat, idle_min in ((0.0, 0, 0), (0.9, 0, 0), (59.999, 59, 0), (119.5, 119, 1), (900.0, 900, 15),
                                         (900.4, 900, 15), (901.0, 901, 15), (1e9, 10 ** 9, 16666666)):
            with self.subTest(idle_s=trimis):
                r = self.raporteaza('ionpc', idle_s=trimis)
                self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
                rand = json.loads(self.fisier('prezenta.json'))['masini']['ionpc']
                self.assertEqual((rand['idle_s'], type(rand['idle_s'])), (stocat, int))
                self.assertEqual(self.masini()['ionpc']['idle_min'], idle_min)
        self.raporteaza('ionpc', idle_s=900.9)
        self.assertEqual(self.masini()['ionpc']['stare'], 'activ', '900.9 -> 900, inca activ')
        self.raporteaza('ionpc', idle_s=901.0)
        self.assertEqual(self.masini()['ionpc']['stare'], 'online')

    def test_idle_s_nan_si_infinit_dau_400(self):
        for literal in ('NaN', 'Infinity', '-Infinity', '-0.5', '-1', '1e400'):
            with self.subTest(literal=literal):
                r = self.client.put('/api/asistent/prezenta/server', data='{"activ": true, "idle_s": %s}' % literal,
                                    headers=dict(self.h(), **{'Content-Type': 'application/json'}))
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'prezenta.json')))

    def test_versiune_null_ca_lipsa(self):
        self.assertEqual(self.raporteaza('server', versiune=None).status_code, 200)
        self.assertIsNone(json.loads(self.fisier('prezenta.json'))['masini']['server']['versiune'])

    def test_valorile_la_limita_trec(self):
        self.assertEqual(self.raporteaza(idle_s=0, versiune='v' * 40).status_code, 200)
        self.assertEqual(self.raporteaza(idle_s=10 ** 9, activ=False).status_code, 200)

    def test_corp_prea_mare_413(self):
        r = self.client.put('/api/asistent/prezenta/server', data=b'{"activ": true, "idle_s": 1, "versiune": "' + b'a' * 40000 + b'"}',
                            headers=dict(self.h(), **{'Content-Type': 'application/json'}))
        self.assertEqual(r.status_code, 413)

    def test_fara_nicio_raportare_toate_trei_sunt_offline_in_ordine_fixa(self):
        m = self.vedere()['masini']
        self.assertEqual([(x['id'], x['nume'], x['stare'], x['ultima'], x['idle_min']) for x in m],
                         [('server', 'Server', 'offline', None, None), ('pc-job', 'PC job', 'offline', None, None),
                          ('ionpc', 'IONPC', 'offline', None, None)])

    def test_ordinea_nu_depinde_de_ordinea_raportarilor(self):
        for masina in ('ionpc', 'server', 'pc-job'):
            self.raporteaza(masina)
        self.assertEqual([m['id'] for m in self.vedere()['masini']], ['server', 'pc-job', 'ionpc'])

    def test_activ_cand_a_raportat_acum_cu_activ_true_si_idle_mic(self):
        self.raporteaza('pc-job', activ=True, idle_s=119)
        self.assertEqual(self.masini()['pc-job'], {'id': 'pc-job', 'nume': 'PC job', 'stare': 'activ',
                                                   'ultima': '2026-11-22T08:00:00Z', 'idle_min': 1})
        self.assertEqual(self.masini()['server']['stare'], 'offline', 'celelalte nu se schimba')

    def test_pragul_de_180_s_online_pana_la_180_inclusiv(self):
        self.raporteaza('server', activ=False, idle_s=10)
        for secunde, stare in ((0, 'online'), (179, 'online'), (180, 'online'), (181, 'offline'), (3600, 'offline')):
            with self.subTest(secunde=secunde):
                self.acum = ACUM + timedelta(seconds=secunde)
                m = self.masini()['server']
                self.assertEqual(m['stare'], stare)
                self.assertEqual(m['ultima'], '2026-11-22T08:00:00Z', 'ultima ramane si cand e offline')

    def test_pragul_de_180_s_se_aplica_si_cand_e_activ(self):
        self.raporteaza('server', activ=True, idle_s=0)
        self.acum = ACUM + timedelta(seconds=180)
        self.assertEqual(self.masini()['server']['stare'], 'activ')
        self.acum = ACUM + timedelta(seconds=181)
        self.assertEqual(self.masini()['server']['stare'], 'offline')

    def test_pragul_de_900_s_de_inactivitate(self):
        for idle_s, stare in ((899, 'activ'), (900, 'activ'), (901, 'online'), (5000, 'online')):
            with self.subTest(idle_s=idle_s):
                self.raporteaza('ionpc', activ=True, idle_s=idle_s)
                self.assertEqual(self.masini()['ionpc']['stare'], stare)

    def test_activ_fals_e_online_oricat_de_mic_ar_fi_idle(self):
        self.raporteaza('ionpc', activ=False, idle_s=0)
        self.assertEqual(self.masini()['ionpc']['stare'], 'online')

    def test_idle_min_se_rotunjeste_in_jos_si_e_null_cand_e_offline(self):
        self.raporteaza('pc-job', activ=True, idle_s=3599)
        self.assertEqual(self.masini()['pc-job']['idle_min'], 59)
        self.raporteaza('pc-job', activ=True, idle_s=59)
        self.assertEqual(self.masini()['pc-job']['idle_min'], 0)
        self.acum = ACUM + timedelta(seconds=181)
        self.assertIsNone(self.masini()['pc-job']['idle_min'])

    def test_masina_revine_dupa_ce_a_fost_offline(self):
        self.raporteaza('pc-job')
        self.acum = ACUM + timedelta(hours=2)
        self.assertEqual(self.masini()['pc-job']['stare'], 'offline')
        self.raporteaza('pc-job')
        self.assertEqual(self.masini()['pc-job']['stare'], 'activ')

    def test_ceasul_serverului_in_urma_nu_da_offline(self):
        """O raportare cu `ultima` in viitor fata de `acum` (ceas dat inapoi) nu o scoate din online."""
        self.raporteaza('server')
        self.acum = ACUM - timedelta(seconds=30)
        self.assertEqual(self.masini()['server']['stare'], 'activ')

    def test_fisierul_de_prezenta_stricat_nu_da_500_si_se_reia(self):
        os.makedirs(self.dir, exist_ok=True)
        for continut in (b'nu e json', b'[]', b'{"masini": []}', b'\xff\xfe'):
            with self.subTest(continut=continut):
                with open(os.path.join(self.dir, 'prezenta.json'), 'wb') as fh:
                    fh.write(continut)
                self.assertEqual([m['stare'] for m in self.vedere()['masini']], ['offline'] * 3)
                self.assertEqual(self.raporteaza('server').status_code, 200)
                self.assertEqual(self.masini()['server']['stare'], 'activ')

    def test_intrari_cu_alta_forma_se_ignora(self):
        os.makedirs(self.dir, exist_ok=True)
        with open(os.path.join(self.dir, 'prezenta.json'), 'w', encoding='utf-8') as fh:
            json.dump({'masini': {'server': 'x', 'pc-job': {'ultima': 'ieri', 'activ': True, 'idle_s': 1},
                                  'ionpc': {'ultima': '2026-11-22T08:00:00Z', 'activ': True, 'idle_s': 'mult'},
                                  'altceva': {'ultima': '2026-11-22T08:00:00Z', 'activ': True, 'idle_s': 1}}}, fh)
        m = self.masini()
        self.assertEqual((m['server']['stare'], m['pc-job']['stare']), ('offline', 'offline'))
        self.assertEqual((m['ionpc']['stare'], m['ionpc']['idle_min']), ('online', None))
        self.assertEqual(len(self.vedere()['masini']), 3)

    def test_fisier_ilizibil_la_scriere_da_500_si_nu_rescrie(self):
        self.raporteaza('server')
        inainte = self.fisier('prezenta.json')
        with mock.patch.object(asistent, '_citeste_prezenta', side_effect=OSError('permisiuni')):
            self.assertEqual(self.raporteaza('ionpc').status_code, 500)
        self.assertEqual(self.fisier('prezenta.json'), inainte)

    def test_get_nu_arata_versiunea_si_toti_cititorii_vad_masinile(self):
        self.raporteaza('server', versiune='9.9')
        for token in (FULL, DEVICE):
            m = self.vedere(token)['masini'][0]
            self.assertEqual(set(m), {'id', 'nume', 'stare', 'ultima', 'idle_min'})


class PrezentaClaude(Baza):
    """v1.3: `claude` optional in prezenta = loginul Claude CLI al masinii (`claude auth status`). Compatibil in ambele sensuri: un client care
    nu-l trimite nu schimba nimic (cheia lipseste din GET), iar cel care il trimite e validat strict."""

    def raporteaza(self, masina='pc-job', token=FULL, **corp):
        corp = dict({'activ': True, 'idle_s': 30}, **corp)
        return self.client.put('/api/asistent/prezenta/%s' % masina, json=corp, headers=self.h(token))

    def masini(self):
        return {m['id']: m for m in self.vedere()['masini']}

    CL = {'logat': False, 'expira': None, 'verificat': '2026-11-22T08:00:00Z'}

    def test_claude_se_stocheaza_si_apare_in_get_doar_la_masina_care_l_a_raportat(self):
        r = self.raporteaza('ionpc', claude=dict(self.CL, expira='2026-12-01T00:00:00Z', logat=True))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.raporteaza('server')
        rand = json.loads(self.fisier('prezenta.json'))['masini']
        self.assertEqual(rand['ionpc']['claude'], {'logat': True, 'expira': '2026-12-01T00:00:00Z', 'verificat': '2026-11-22T08:00:00Z'})
        self.assertNotIn('claude', rand['server'], 'un client vechi: fisierul ramane cum era')
        m = self.masini()
        self.assertEqual(m['ionpc']['claude'], {'logat': True, 'expira': '2026-12-01T00:00:00Z', 'verificat': '2026-11-22T08:00:00Z'})
        self.assertNotIn('claude', m['server'])
        self.assertNotIn('claude', m['pc-job'], 'nereportata niciodata: nici cheia')
        self.assertEqual(set(m['server']), {'id', 'nume', 'stare', 'ultima', 'idle_min'}, 'forma veche, neschimbata')

    def test_claude_delogat_si_campurile_optionale_lipsa_se_intorc_ca_null(self):
        self.assertEqual(self.raporteaza('ionpc', claude={'logat': False}).status_code, 200)
        self.assertEqual(self.masini()['ionpc']['claude'], {'logat': False, 'expira': None, 'verificat': None})
        self.assertEqual(self.raporteaza('ionpc', claude=None).status_code, 200, 'null = lipsa')
        self.assertNotIn('claude', self.masini()['ionpc'])

    def test_claude_idempotent_si_ultima_raportare_inlocuieste_pe_cea_veche(self):
        self.raporteaza('pc-job', claude=self.CL)
        prima = self.fisier('prezenta.json')
        self.assertEqual(self.raporteaza('pc-job', claude=self.CL).status_code, 200)
        self.assertEqual(self.fisier('prezenta.json'), prima)
        self.raporteaza('pc-job', claude=dict(self.CL, logat=True))
        self.assertTrue(self.masini()['pc-job']['claude']['logat'], 'raportarea de acum a inlocuit-o pe cea de dinainte')

    def test_claude_invalid_da_400_cu_calea_si_nu_atinge_fisierul(self):
        for claude, cale in (({}, 'corpul.claude.logat'), ({'logat': 'da'}, 'corpul.claude.logat'), ({'logat': 1}, 'corpul.claude.logat'),
                             ({'logat': True, 'x': 1}, 'corpul.claude.x'), ({'logat': True, 'expira': 'maine'}, 'corpul.claude.expira'),
                             ({'logat': True, 'verificat': 5}, 'corpul.claude.verificat'), ('logat', 'corpul.claude'), ([True], 'corpul.claude'),
                             ({'logat': True, 'expira': '2026-12-01'}, 'corpul.claude.expira')):
            with self.subTest(claude=claude):
                r = self.raporteaza('ionpc', claude=claude)
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn(cale, r.get_json()['error'])
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'prezenta.json')))

    def test_un_rand_stocat_cu_claude_stricat_nu_strica_get(self):
        os.makedirs(self.dir, exist_ok=True)
        with open(os.path.join(self.dir, 'prezenta.json'), 'w', encoding='utf-8') as fh:
            json.dump({'masini': {'ionpc': {'ultima': '2026-11-22T08:00:00Z', 'activ': True, 'idle_s': 1, 'versiune': None, 'claude': 'x'},
                                  'server': {'ultima': '2026-11-22T08:00:00Z', 'activ': True, 'idle_s': 1, 'versiune': None,
                                             'claude': {'logat': 'da'}}}}, fh)
        m = self.masini()
        self.assertNotIn('claude', m['ionpc'])
        self.assertNotIn('claude', m['server'])


class PrezentaResurse(Baza):
    """v1.11: `resurse` optional in prezenta = cat de ocupata e masina (procesor, memorie, swap, lucrari grele, lucrarea cozii, limita Claude). Compatibil in
    ambele sensuri: un client care nu-l trimite nu schimba nimic (cheia lipseste din GET), iar cel care il trimite e validat strict."""

    def raporteaza(self, masina='ionpc', token=FULL, **corp):
        corp = dict({'activ': True, 'idle_s': 30}, **corp)
        return self.client.put('/api/asistent/prezenta/%s' % masina, json=corp, headers=self.h(token))

    def masini(self):
        return {m['id']: m for m in self.vedere()['masini']}

    COMPLET = {'cpu': {'nuclee': 32, 'utilizare_pct': 12, 'incarcare_1m': 3.14159},
               'ram': {'total_mb': 31667, 'disponibil_mb': 20226}, 'swap': {'total_mb': 8191, 'folosit_mb': 4603},
               'grele': {'ocupate': 2, 'total': 6, 'emulator': False}, 'coada': {'ruleaza': 1},
               'limita': {'atinsa': True, 'pana_la': '2026-11-22T20:10:00Z'}}

    def test_resursele_se_stocheaza_si_apar_in_get_doar_la_masina_care_le_a_raportat(self):
        r = self.raporteaza('ionpc', resurse=self.COMPLET)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.raporteaza('server')
        m = self.masini()
        self.assertEqual(m['ionpc']['resurse'], dict(self.COMPLET, cpu={'nuclee': 32, 'utilizare_pct': 12, 'incarcare_1m': 3.14}), 'incarcarea se rotunjeste la 2 zecimale')
        self.assertEqual(json.loads(self.fisier('prezenta.json'))['masini']['ionpc']['resurse'], m['ionpc']['resurse'])
        self.assertNotIn('resurse', m['server'], 'un client vechi: cheia lipseste')
        self.assertNotIn('resurse', m['pc-job'], 'nereportata niciodata: nici cheia')
        self.assertEqual(set(m['server']), {'id', 'nume', 'stare', 'ultima', 'idle_min'}, 'forma veche, neschimbata')

    def test_grupurile_lipsa_sau_null_nu_apar_si_incarcarea_poate_fi_null(self):
        r = self.raporteaza('pc-job', resurse={'cpu': {'nuclee': 8, 'utilizare_pct': 5, 'incarcare_1m': None}, 'ram': {'total_mb': 16000, 'disponibil_mb': 9000},
                                               'swap': None, 'grele': None})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(self.masini()['pc-job']['resurse'], {'cpu': {'nuclee': 8, 'utilizare_pct': 5, 'incarcare_1m': None},
                                                              'ram': {'total_mb': 16000, 'disponibil_mb': 9000}})
        self.assertEqual(self.raporteaza('pc-job', resurse={'cpu': {'nuclee': 8, 'utilizare_pct': 5}}).status_code, 200, 'incarcare_1m poate lipsi')
        self.assertEqual(self.raporteaza('pc-job', resurse={}).status_code, 200)
        self.assertNotIn('resurse', self.masini()['pc-job'], 'obiect gol = nimic de aratat')
        self.assertEqual(self.raporteaza('pc-job', resurse=None).status_code, 200, 'null = lipsa')

    def test_o_masina_offline_nu_arata_resurse(self):
        self.raporteaza('ionpc', resurse=self.COMPLET)
        self.acum = ACUM + timedelta(seconds=181)
        m = self.masini()['ionpc']
        self.assertEqual(m['stare'], 'offline')
        self.assertNotIn('resurse', m, 'o valoare veche ar minti')
        self.assertIn('resurse', json.loads(self.fisier('prezenta.json'))['masini']['ionpc'], 'ramane stocata')

    def test_idempotent_si_ultima_raportare_inlocuieste_pe_cea_veche(self):
        self.raporteaza('ionpc', resurse=self.COMPLET)
        prima = self.fisier('prezenta.json')
        self.assertEqual(self.raporteaza('ionpc', resurse=self.COMPLET).status_code, 200)
        self.assertEqual(self.fisier('prezenta.json'), prima)
        self.raporteaza('ionpc', resurse={'ram': {'total_mb': 100, 'disponibil_mb': 1}})
        self.assertEqual(self.masini()['ionpc']['resurse'], {'ram': {'total_mb': 100, 'disponibil_mb': 1}})
        self.raporteaza('ionpc')
        self.assertNotIn('resurse', self.masini()['ionpc'], 'o raportare fara resurse nu le tine pe cele vechi')

    def test_resurse_invalide_dau_400_cu_calea_si_nu_ating_fisierul(self):
        ok = self.COMPLET
        cazuri = (
            ('x', 'corpul.resurse'), ([1], 'corpul.resurse'), ({'gpu': {}}, 'corpul.resurse.gpu'),
            ({'cpu': 5}, 'corpul.resurse.cpu'), ({'cpu': {'nuclee': 0, 'utilizare_pct': 1}}, 'corpul.resurse.cpu.nuclee'),
            ({'cpu': {'nuclee': 4, 'utilizare_pct': 101}}, 'corpul.resurse.cpu.utilizare_pct'),
            ({'cpu': {'nuclee': 4, 'utilizare_pct': -1}}, 'corpul.resurse.cpu.utilizare_pct'),
            ({'cpu': {'nuclee': 4, 'utilizare_pct': 1.5}}, 'corpul.resurse.cpu.utilizare_pct'),
            ({'cpu': {'nuclee': 4, 'utilizare_pct': True}}, 'corpul.resurse.cpu.utilizare_pct'),
            ({'cpu': {'nuclee': 4}}, 'corpul.resurse.cpu.utilizare_pct'),
            ({'cpu': {'nuclee': 4, 'utilizare_pct': 1, 'incarcare_1m': 'mare'}}, 'corpul.resurse.cpu.incarcare_1m'),
            ({'cpu': {'nuclee': 4, 'utilizare_pct': 1, 'incarcare_1m': -0.5}}, 'corpul.resurse.cpu.incarcare_1m'),
            ({'cpu': {'nuclee': 4, 'utilizare_pct': 1, 'x': 1}}, 'corpul.resurse.cpu.x'),
            ({'ram': {'total_mb': 100, 'disponibil_mb': 101}}, 'corpul.resurse.ram.disponibil_mb'),
            ({'ram': {'total_mb': '100', 'disponibil_mb': 1}}, 'corpul.resurse.ram.total_mb'),
            ({'ram': {'total_mb': 100}}, 'corpul.resurse.ram.disponibil_mb'),
            ({'ram': {'total_mb': 10 ** 9, 'disponibil_mb': 1}}, 'corpul.resurse.ram.total_mb'),
            ({'swap': {'total_mb': 10, 'folosit_mb': 11}}, 'corpul.resurse.swap.folosit_mb'),
            ({'grele': {'ocupate': 7, 'total': 6, 'emulator': False}}, 'corpul.resurse.grele.ocupate'),
            ({'grele': {'ocupate': 1, 'total': 6, 'emulator': 'nu'}}, 'corpul.resurse.grele.emulator'),
            ({'coada': {'ruleaza': -1}}, 'corpul.resurse.coada.ruleaza'),
            ({'coada': {'ruleaza': 1, 'x': 1}}, 'corpul.resurse.coada.x'),
            ({'limita': {'atinsa': 1}}, 'corpul.resurse.limita.atinsa'),
            ({'limita': {'atinsa': True, 'pana_la': 'maine'}}, 'corpul.resurse.limita.pana_la'),
            ({'limita': {'atinsa': True, 'pana_la': '2026-11-22'}}, 'corpul.resurse.limita.pana_la'),
            ({'limita': {'pana_la': None}}, 'corpul.resurse.limita.atinsa'),
        )
        for resurse, cale in cazuri:
            with self.subTest(resurse=resurse):
                r = self.raporteaza('ionpc', resurse=resurse)
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn(cale, r.get_json()['error'])
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'prezenta.json')))
        self.assertEqual(self.raporteaza('ionpc', resurse=ok).status_code, 200)

    def test_un_client_fara_resurse_nu_vede_nicio_schimbare_si_cel_cu_claude_si_resurse_merge(self):
        self.assertEqual(self.raporteaza('server').status_code, 200)
        self.assertEqual(set(self.masini()['server']), {'id', 'nume', 'stare', 'ultima', 'idle_min'})
        r = self.raporteaza('ionpc', claude={'logat': True}, resurse=self.COMPLET)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        m = self.masini()['ionpc']
        self.assertTrue(m['claude']['logat'])
        self.assertEqual(m['resurse']['ram'], {'total_mb': 31667, 'disponibil_mb': 20226})

    def test_dispozitivul_nu_poate_raporta_resurse_si_capabilitatea_e_anuntata(self):
        self.assertEqual(self.raporteaza('ionpc', token=DEVICE, resurse=self.COMPLET).status_code, 403)
        self.assertIn('resurse', self.vedere()['capabilitati'])

    def test_un_rand_stocat_cu_resurse_stricate_nu_strica_get(self):
        os.makedirs(self.dir, exist_ok=True)
        with open(os.path.join(self.dir, 'prezenta.json'), 'w', encoding='utf-8') as fh:
            json.dump({'masini': {'ionpc': {'ultima': '2026-11-22T08:00:00Z', 'activ': True, 'idle_s': 1, 'versiune': None, 'resurse': 'x'},
                                  'server': {'ultima': '2026-11-22T08:00:00Z', 'activ': True, 'idle_s': 1, 'versiune': None,
                                             'resurse': {'ram': {'total_mb': 1, 'disponibil_mb': 5}}}}}, fh)
        m = self.masini()
        self.assertNotIn('resurse', m['ionpc'])
        self.assertNotIn('resurse', m['server'])


# --------------------------------------------------------------------------- v1.2: detaliile unui mesaj

class Detalii(Baza):

    MD = '# Raport\n\nAm facut **ceva**.\n\n- unu\n- doi\n'

    def mesaj_asistent(self, **camp):
        r = self.scrie_asistent(tip='rezultat', text='Gata, am facut ceva', **camp)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['id']

    def pune_detalii(self, id_, detalii, token=FULL):
        return self.client.put('/api/asistent/fir/%s/detalii' % id_, json={'detalii': detalii}, headers=self.h(token))

    def citeste(self, id_, token=DEVICE):
        return self.client.get('/api/asistent/fir/%s/detalii' % id_, headers=self.h(token))

    def pe_disc(self):
        d = os.path.join(self.dir, 'detalii')
        return sorted(os.listdir(d)) if os.path.isdir(d) else []

    def are(self, id_):
        return next(m for m in self.vedere()['fir'] if m['id'] == id_)['are_detalii']

    def umple(self, n):
        """Fir cu `n` mesaje terminate ale asistentului, id-uri m_000064, m_000065, ..."""
        self.scrie_randuri('fir.jsonl', [{'id': 'm_%06x' % (i + 100), 'ts': '2026-11-21T07:00:00Z', 'cine': 'asistent',
                                          'tip': 'info', 'text': 'x', 'stare': None, 'loc': 'chat'} for i in range(n)])

    # ----- la POST

    def test_post_cu_detalii_scrie_fisierul_si_nu_il_pune_in_fir(self):
        r = self.scrie_asistent(tip='rezultat', text='Gata', detalii='  \n' + self.MD + '\n  ')
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual(sorted(r.get_json()), ['id', 'push'])
        id_ = r.get_json()['id']
        self.assertEqual(self.pe_disc(), [id_ + '.md'])
        self.assertEqual(self.fisier('detalii/%s.md' % id_).decode('utf-8'), self.MD.strip(), 'se stocheaza dupa strip')
        self.assertNotIn('detalii', self.randuri('fir.jsonl')[0])
        self.assertNotIn(b'Raport', self.fisier('fir.jsonl'))
        m = next(m for m in self.vedere()['fir'] if m['id'] == id_)
        self.assertTrue(m['are_detalii'])
        self.assertNotIn('detalii', m, 'GET-ul ramane mic: doar are_detalii')
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.dir, 'detalii', id_ + '.md')).st_mode), 0o600)

    def test_post_cu_detalii_null_sau_fara_ele_nu_scrie_nimic(self):
        a = self.mesaj_asistent(detalii=None)
        b = self.mesaj_asistent()
        self.assertEqual(self.pe_disc(), [])
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'detalii')), 'directorul se creeaza doar la nevoie')
        self.assertEqual((self.are(a), self.are(b)), (False, False))

    def test_post_cu_detalii_valide_la_limita(self):
        for nume, detalii, asteptat in (('exact 65536', 'a' * 65536, 65536), ('cu spatii la capete', ' \n' + 'b' * 65536 + '\t ', 65536),
                                        ('un caracter', 'x', 1), ('diacritice si emoji', 'ț ă î ș \U0001F600' * 3000, None)):
            with self.subTest(nume):
                id_ = self.mesaj_asistent(detalii=detalii)
                continut = self.fisier('detalii/%s.md' % id_).decode('utf-8')
                self.assertEqual(continut, detalii.strip())
                if asteptat:
                    self.assertEqual(len(continut), asteptat)

    def test_post_cu_detalii_invalide_da_400_cu_calea_si_nu_scrie_nimic(self):
        cazuri = (('numar', 5), ('lista', ['a']), ('obiect', {'a': 1}), ('bool', True), ('gol', ''),
                  ('numai spatii', ' \n\t '), ('65537', 'a' * 65537), ('65537 cu spatii', ' ' + 'a' * 65537),
                  ('surogat', 'ok \ud83d rau'))
        for nume, detalii in cazuri:
            with self.subTest(nume):
                r = self.client.post('/api/asistent/fir', headers=self.h(FULL),
                                     data=json.dumps({'cine': 'asistent', 'tip': 'rezultat', 'text': 'x', 'detalii': detalii}),
                                     content_type='application/json')
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn('corpul.detalii', r.get_json()['error'])
        self.assertEqual(self.randuri('fir.jsonl'), [], 'niciun mesaj scris')
        self.assertEqual(self.pe_disc(), [])

    def test_detalii_pe_mesajul_lui_ion_da_400(self):
        for token, extra in ((DEVICE, {}), (FULL, {'cine': 'ion'})):
            with self.subTest(token=token):
                r = self.client.post('/api/asistent/fir', json=dict({'text': 'salut', 'detalii': 'x'}, **extra), headers=self.h(token))
                self.assertEqual(r.status_code, 400)
                self.assertIn('corpul.detalii', r.get_json()['error'])
        self.assertEqual(self.pe_disc(), [])

    def test_corpul_cel_mare_trece_doar_la_mesajul_asistentului(self):
        mare = '\U0001F600' * 65536                              # 65 536 de caractere = ~786 KB scapate in JSON
        id_ = self.mesaj_asistent(detalii=mare)
        self.assertEqual(self.citeste(id_).get_json()['detalii'], mare)
        self.assertEqual(self.scrie_ion('x' * 40000).status_code, 413, 'mesajul lui Ion are tot plafonul de 32 KB')
        r = self.client.post('/api/asistent/fir', data=b'{"cine":"asistent","tip":"info","text":"' + b'a' * (1024 * 1024) + b'"}',
                             content_type='application/json', headers=self.h(FULL))
        self.assertEqual(r.status_code, 413)

    def test_cererea_trimisa_de_doua_ori_dubleaza_mesajul_si_fisierul(self):
        a, b = (self.mesaj_asistent(detalii=self.MD) for _ in range(2))
        self.assertNotEqual(a, b)
        self.assertEqual(self.pe_disc(), sorted([a + '.md', b + '.md']))

    def test_scrierea_firului_care_pica_nu_lasa_fisier(self):
        inainte = self.mesaj_asistent()
        fir = self.fisier('fir.jsonl')
        with self.comit_pica():
            r = self.scrie_asistent(tip='rezultat', text='x', detalii=self.MD)
        self.assertEqual(r.status_code, 500)
        self.assertEqual(self.pe_disc(), [])
        self.assertEqual(self.fisier('fir.jsonl'), fir)
        self.assertTrue(inainte)

    def test_scrierea_fisierului_care_pica_da_500_fara_mesaj(self):
        with mock.patch.object(asistent, '_scrie_detalii', side_effect=OSError('permisiuni')):
            r = self.scrie_asistent(tip='rezultat', text='x', detalii=self.MD)
        self.assertEqual(r.status_code, 500)
        self.assertEqual(self.randuri('fir.jsonl'), [])

    # ----- PUT

    def test_put_pune_inlocuieste_si_sterge(self):
        id_ = self.mesaj_asistent()
        self.assertFalse(self.are(id_))
        r = self.pune_detalii(id_, '\n' + self.MD)
        self.assertEqual((r.status_code, r.get_json()), (200, {'ok': True, 'id': id_, 'are_detalii': True}))
        self.assertTrue(self.are(id_))
        self.assertEqual(self.fisier('detalii/%s.md' % id_).decode('utf-8'), self.MD.strip())
        self.assertEqual(self.pune_detalii(id_, 'Nou').get_json()['are_detalii'], True)
        self.assertEqual(self.fisier('detalii/%s.md' % id_), b'Nou')
        r = self.pune_detalii(id_, None)
        self.assertEqual((r.status_code, r.get_json()), (200, {'ok': True, 'id': id_, 'are_detalii': False}))
        self.assertEqual(self.pe_disc(), [])
        self.assertFalse(self.are(id_))
        self.assertEqual(self.pune_detalii(id_, None).status_code, 200, 'null pe un mesaj fara detalii e tot 200')
        self.assertEqual(self.citeste(id_).status_code, 404)

    def test_put_aceeasi_cerere_de_doua_ori_lasa_acelasi_fisier(self):
        id_ = self.mesaj_asistent()
        self.pune_detalii(id_, self.MD)
        prima = self.fisier('detalii/%s.md' % id_)
        self.acum += timedelta(seconds=90)
        self.assertEqual(self.pune_detalii(id_, self.MD).status_code, 200)
        self.assertEqual(self.fisier('detalii/%s.md' % id_), prima)
        self.assertEqual(self.pe_disc(), [id_ + '.md'], 'niciun .tmp ramas')
        self.assertEqual(self.citeste(id_).get_json()['ts'], '2026-11-22T08:01:30Z', 'doar ts avanseaza')

    def test_put_nu_schimba_mesajul_ci_doar_rev_cand_are_detalii_se_schimba(self):
        """v1.9: `are_detalii` e pe mesaj, deci prima punere (sau stergerea) da randului un `rev` nou, ca `?dupa=` sa-l intoarca;
        o a doua punere (are_detalii ramane true) nu rescrie firul."""
        id_ = self.mesaj_asistent()
        inainte = self.randuri('fir.jsonl')[0]
        self.pune_detalii(id_, self.MD)
        dupa = self.randuri('fir.jsonl')[0]
        schimbate = {k for k in set(inainte) | set(dupa) if inainte.get(k) != dupa.get(k)}
        self.assertEqual(schimbate, {'cu_detalii', 'rev'})
        self.assertGreater(dupa['rev'], inainte['rev'])
        fir = self.fisier('fir.jsonl')
        self.pune_detalii(id_, self.MD + ' (a doua oara)')
        self.assertEqual(self.fisier('fir.jsonl'), fir)
        self.pune_detalii(id_, None)
        self.assertGreater(self.randuri('fir.jsonl')[0]['rev'], dupa['rev'], 'stergerea schimba si ea are_detalii')

    def test_put_mesaj_necunoscut_404_si_mesajul_lui_ion_409(self):
        self.mesaj_asistent()
        ion = self.scrie_ion().get_json()['id']
        for id_, status in (('m_abcdef', 404), (ion, 409)):
            with self.subTest(id_=id_):
                r = self.pune_detalii(id_, 'x')
                self.assertEqual(r.status_code, status, r.get_data(as_text=True))
                self.assertEqual(self.pune_detalii(id_, None).status_code, status, 'si null verifica mesajul')
        self.assertEqual(self.pe_disc(), [])

    def test_put_acces(self):
        id_ = self.mesaj_asistent()
        self.assertEqual(self.pune_detalii(id_, 'x', token=DEVICE).status_code, 403)
        self.assertEqual(self.pune_detalii(id_, 'x', token=None).status_code, 401)
        self.assertEqual(self.pune_detalii(id_, 'x', token='gresit').status_code, 401)
        self.assertEqual(self.pe_disc(), [])

    def test_put_cu_sesiune_trece(self):
        id_ = self.mesaj_asistent()
        self.login()
        self.client.get('/api/asistent')
        csrf = {'X-CSRF-Token': self.client.get_cookie('csrf_token').value}
        r = self.client.put('/api/asistent/fir/%s/detalii' % id_, json={'detalii': 'din sesiune'}, headers=csrf)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(self.client.get('/api/asistent/fir/%s/detalii' % id_).get_json()['detalii'], 'din sesiune')

    def test_put_corp_invalid_da_400_si_lasa_fisierul_vechi(self):
        id_ = self.mesaj_asistent(detalii='vechi')
        cazuri = (('lipsa cheii', {}), ('camp necunoscut', {'detalii': 'x', 'alt': 1}), ('numar', {'detalii': 7}),
                  ('lista', {'detalii': []}), ('gol', {'detalii': ''}), ('spatii', {'detalii': '  \n'}),
                  ('65537', {'detalii': 'a' * 65537}), ('lista in loc de obiect', ['x']))
        for nume, corp in cazuri:
            with self.subTest(nume):
                r = self.client.put('/api/asistent/fir/%s/detalii' % id_, json=corp, headers=self.h(FULL))
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn('corpul', r.get_json()['error'])
        r = self.client.put('/api/asistent/fir/%s/detalii' % id_, headers=self.h(FULL),
                            data='{"detalii": "a\\ud83db"}', content_type='application/json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('corpul.detalii', r.get_json()['error'])
        self.assertEqual(self.client.put('/api/asistent/fir/%s/detalii' % id_, headers=self.h(FULL), data='nu e json',
                                         content_type='application/json').status_code, 400)
        self.assertEqual(self.fisier('detalii/%s.md' % id_), b'vechi')

    def test_put_la_limita_si_peste_ea(self):
        id_ = self.mesaj_asistent()
        self.assertEqual(self.pune_detalii(id_, 'a' * 65536).status_code, 200)
        self.assertEqual(self.pune_detalii(id_, 'a' * 65536 + ' \n').status_code, 200)
        self.assertEqual(self.pune_detalii(id_, 'a' * 65537).status_code, 400)
        r = self.client.put('/api/asistent/fir/%s/detalii' % id_, headers=self.h(FULL), content_type='application/json',
                            data=b'{"detalii": "' + b'a' * (1024 * 1024) + b'"}')
        self.assertEqual(r.status_code, 413)
        self.assertEqual(len(self.fisier('detalii/%s.md' % id_)), 65536)

    def test_put_eroare_de_disc_da_500_si_pastreaza_ce_era(self):
        id_ = self.mesaj_asistent(detalii='vechi')
        with mock.patch.object(asistent, '_scrie_atomic', side_effect=OSError('disc plin')):
            r = self.pune_detalii(id_, 'nou')
        self.assertEqual(r.status_code, 500)
        self.assertEqual(self.fisier('detalii/%s.md' % id_), b'vechi')

    def test_put_cu_firul_ilizibil_da_500_fara_scriere(self):
        id_ = self.mesaj_asistent()
        with self.baza_pica():
            self.assertEqual(self.pune_detalii(id_, 'x').status_code, 500)
        self.assertEqual(self.pe_disc(), [])

    # ----- id-ul nu poate iesi din detalii/

    ID_RELE = ('..', '.', '..%2f..%2fregistru', '%2e%2e', 'm_abcdef%2f..%2f..%2fregistru', 'm_abcdef%5c..', 'm_abcdef%00',
               'm_abcdef%0a', 'm_abcde', 'm_' + 'a' * 17, 'M_ABCDEF', 'm_abcdeg', 'm_abcdef.md', ' m_abcdef', 'registru.json',
               'm_abcdef/..', 'm_abcdef/../../registru')

    def test_id_cu_traversare_de_cale_da_404_si_nu_scrie_nimic(self):
        self.mesaj_asistent()
        lista = self.lista_dir()
        radacina = sorted(os.listdir(os.path.dirname(self.dir)))
        for id_ in self.ID_RELE:
            for metoda, token, corp in (('put', FULL, {'detalii': 'x'}), ('put', FULL, {'detalii': None}), ('get', DEVICE, None),
                                        ('get', FULL, None)):
                with self.subTest(id_=id_, metoda=metoda, token=token):
                    r = self.client.open('/api/asistent/fir/%s/detalii' % id_, method=metoda.upper(), json=corp, headers=self.h(token))
                    self.assertEqual(r.status_code, 404, r.get_data(as_text=True))
        self.assertEqual(self.lista_dir(), lista, 'nimic nou in directorul asistentului')
        self.assertEqual(sorted(os.listdir(os.path.dirname(self.dir))), radacina, 'nimic in afara lui')

    def test_functiile_de_disc_refuza_singure_un_id_rau(self):
        for id_ in ('..', '../x', 'm_abcdef/../x', 'm_abc', 'm_abcdef\n', '', None, 5, 'm_abcdef.md'):
            with self.subTest(id_=id_):
                for f in (asistent._nume_detalii, asistent._citeste_detalii, asistent._sterge_detalii):
                    with self.assertRaises(ValueError):
                        f(id_)
                with self.assertRaises(ValueError):
                    asistent._scrie_detalii(id_, 'x')
        self.assertEqual(asistent._nume_detalii('m_abcdef'), os.path.join('detalii', 'm_abcdef.md'))

    def test_un_fisier_strain_din_director_nu_se_numara_ca_detalii(self):
        id_ = self.mesaj_asistent()
        os.makedirs(os.path.join(self.dir, 'detalii'))
        for nume in (id_ + '.txt', id_ + '.md.abc123.tmp', 'x.md', id_ + '.md.bak'):
            with open(os.path.join(self.dir, 'detalii', nume), 'w') as fh:
                fh.write('x')
        self.assertFalse(self.are(id_))
        self.assertEqual(self.citeste(id_).status_code, 404)

    # ----- GET

    def test_get_intoarce_id_detalii_si_ts_la_toate_felurile_de_acces(self):
        id_ = self.mesaj_asistent()
        self.pune_detalii(id_, self.MD)
        asteptat = {'id': id_, 'detalii': self.MD.strip(), 'ts': '2026-11-22T08:00:00Z'}
        for token in (DEVICE, FULL):
            with self.subTest(token=token):
                r = self.citeste(id_, token)
                self.assertEqual((r.status_code, r.get_json()), (200, asteptat))
        self.login()
        self.assertEqual(self.client.get('/api/asistent/fir/%s/detalii' % id_).get_json(), asteptat)

    def test_get_ts_e_momentul_scrierii(self):
        id_ = self.mesaj_asistent()
        self.acum = ACUM + timedelta(hours=3, minutes=7, seconds=9)
        self.pune_detalii(id_, 'x')
        self.assertEqual(self.citeste(id_).get_json()['ts'], '2026-11-22T11:07:09Z')

    def test_get_diacritice_emoji_si_sfarsituri_de_linie_se_intorc_intacte(self):
        text = 'Titlu ăîșțâ \U0001F600\r\n\r\n```py\nprint(1)\n```\n\ttab\n\u2028 sep'
        id_ = self.mesaj_asistent()
        self.pune_detalii(id_, text)
        self.assertEqual(self.citeste(id_).get_json()['detalii'], text.strip())

    def test_get_404_mesaj_necunoscut_fara_detalii_sau_al_lui_ion(self):
        fara = self.mesaj_asistent()
        ion = self.scrie_ion().get_json()['id']
        for id_, motiv in (('m_abcdef', 'necunoscut'), (fara, 'nu are detalii'), (ion, 'nu are detalii')):
            with self.subTest(id_=id_):
                r = self.citeste(id_)
                self.assertEqual(r.status_code, 404)
                self.assertIn(motiv, r.get_json()['error'])

    def test_get_fisier_fara_mesaj_in_fir_da_404(self):
        os.makedirs(os.path.join(self.dir, 'detalii'))
        with open(os.path.join(self.dir, 'detalii', 'm_abcdef.md'), 'w') as fh:
            fh.write('orfan')
        self.assertEqual(self.citeste('m_abcdef').status_code, 404)

    def test_get_fisier_stricat_da_500(self):
        id_ = self.mesaj_asistent(detalii='x')
        with open(os.path.join(self.dir, 'detalii', id_ + '.md'), 'wb') as fh:
            fh.write(b'\xff\xfe')
        self.assertEqual(self.citeste(id_).status_code, 500)

    # ----- are_detalii

    def test_are_detalii_e_false_pe_mesajele_vechi_si_pe_cele_ale_lui_ion(self):
        self.scrie_randuri('fir.jsonl', [
            {'id': 'm_000001', 'ts': '2026-11-20T07:00:00Z', 'cine': 'asistent', 'tip': 'rezultat', 'text': 'vechi',
             'link': 'inbox/claude/2026-11-20_x.md', 'stare': None},
            {'id': 'm_000002', 'ts': '2026-11-20T07:01:00Z', 'cine': 'ion', 'tip': 'mesaj', 'text': 'bun', 'stare': 'nou'}])
        self.assertEqual([m['are_detalii'] for m in self.vedere()['fir']], [False, False])
        self.assertEqual([m['are_detalii'] for m in self.noi()], [False])
        self.assertEqual(self.vedere(FULL)['fir'][0]['are_detalii'], False)

    def test_are_detalii_pe_get_si_pe_fir_noi(self):
        a = self.mesaj_asistent()
        b = self.mesaj_asistent()
        self.pune_detalii(b, 'x')
        self.assertEqual([m['are_detalii'] for m in self.vedere()['fir']], [False, True])
        self.assertEqual(a != b, True)
        self.assertEqual(self.noi(), [])
        self.scrie_ion()
        self.assertEqual([m['are_detalii'] for m in self.noi()], [False])

    def test_directorul_de_detalii_ilizibil_nu_strica_get_ul(self):
        self.mesaj_asistent()
        with mock.patch.object(asistent.os, 'listdir', side_effect=PermissionError('x')):
            self.assertEqual([m['are_detalii'] for m in self.vedere()['fir']], [False])

    # ----- plafonul de 500 si cursa

    def test_la_plafon_mesajul_scos_isi_pierde_fisierul(self):
        self.umple(500)
        for id_ in ('m_000064', 'm_000065', 'm_000200'):
            self.assertEqual(self.pune_detalii(id_, 'detalii ' + id_).status_code, 200)
        self.assertEqual(self.scrie_asistent(text='nou', loc='chat').status_code, 201)
        randuri = self.randuri('fir.jsonl')
        self.assertEqual((len(randuri), randuri[0]['id']), (500, 'm_000065'))
        self.assertEqual(self.pe_disc(), ['m_000065.md', 'm_000200.md'])
        self.assertEqual(self.citeste('m_000064').status_code, 404)
        self.assertEqual(self.pune_detalii('m_000064', 'tarziu').status_code, 404)
        self.assertEqual(self.pe_disc(), ['m_000065.md', 'm_000200.md'], 'PUT-ul pe un mesaj scos nu lasa orfan')
        self.assertEqual(self.citeste('m_000065').get_json()['detalii'], 'detalii m_000065')

    def test_la_plafon_mesajul_lui_ion_scoate_si_el_fisierul(self):
        self.umple(500)
        self.pune_detalii('m_000064', 'x')
        self.assertEqual(self.scrie_ion().status_code, 201)
        self.assertEqual(self.pe_disc(), [])

    def test_la_plafon_cu_toate_deschise_cade_cea_mai_veche_cu_fisierul_ei(self):
        self.scrie_randuri('fir.jsonl', [{'id': 'm_%06x' % i, 'ts': '2026-11-21T06:00:00Z', 'cine': 'asistent', 'tip': 'intrebare',
                                          'text': 'Unde?', 'optiuni': [{'id': 'server', 'eticheta': 'Server'}], 'stare': None}
                                         for i in range(1, 501)])
        self.pune_detalii('m_000001', 'a')
        self.pune_detalii('m_000002', 'b')
        self.assertEqual(self.scrie_asistent(text='nou', loc='chat').status_code, 201)
        self.assertEqual(self.pe_disc(), ['m_000002.md'])

    def test_la_plafon_mesajele_pastrate_isi_tin_fisierul(self):
        """Intrebarea deschisa nu cade la plafon si nici fisierul ei."""
        self.scrie_randuri('fir.jsonl', [{'id': 'm_000001', 'ts': '2026-11-21T06:00:00Z', 'cine': 'asistent', 'tip': 'intrebare',
                                          'text': 'Unde?', 'optiuni': [{'id': 'server', 'eticheta': 'Server'}], 'stare': None}]
                          + [{'id': 'm_%06x' % (i + 100), 'ts': '2026-11-21T07:00:00Z', 'cine': 'asistent', 'tip': 'info',
                              'text': 'x', 'stare': None, 'loc': 'chat'} for i in range(499)])
        self.pune_detalii('m_000001', 'ramane')
        self.pune_detalii('m_000064', 'cade')
        self.scrie_asistent(text='nou', loc='chat')
        self.assertEqual(self.pe_disc(), ['m_000001.md'])

    def test_fisierele_fara_mesaj_se_matura_la_urmatoarea_scriere_a_firului(self):
        id_ = self.mesaj_asistent(detalii='ramane')
        d = os.path.join(self.dir, 'detalii')
        for nume in ('m_ffffff.md', 'm_0123456789abcdef.md'):
            with open(os.path.join(d, nume), 'w') as fh:
                fh.write('orfan')
        for nume in ('README.txt', 'm_ffffff.md.a1b2c3.tmp'):
            with open(os.path.join(d, nume), 'w') as fh:
                fh.write('nu e fisier de detalii')
        self.scrie_ion()
        self.assertEqual(self.pe_disc(), sorted([id_ + '.md', 'README.txt', 'm_ffffff.md.a1b2c3.tmp']))

    def test_o_stergere_care_pica_nu_strica_scrierea_firului(self):
        self.umple(500)
        self.pune_detalii('m_000064', 'x')
        with mock.patch.object(asistent, '_sterge_detalii', side_effect=PermissionError('x')):
            self.assertEqual(self.scrie_asistent(text='nou', loc='chat').status_code, 201)
        self.assertEqual(self.pe_disc(), ['m_000064.md'], 'ramas orfan, dar cererea a trecut')
        self.assertEqual(self.scrie_asistent(text='inca unul', loc='chat').status_code, 201)
        self.assertEqual(self.pe_disc(), [], 'urmatoarea scriere a firului il matura')

    def test_put_pe_un_mesaj_care_iese_din_fir_chiar_atunci_nu_lasa_orfan(self):
        """Intercalarea cea rea, fortata: PUT-ul a gasit mesajul in fir, iar chiar inainte sa scrie fisierul porneste alta
        cerere care scoate mesajul la plafon. Cu blocarea, a doua cerere asteapta sfarsitul PUT-ului si apoi matura fisierul;
        fara ea, ar matura inaintea scrierii si fisierul ar ramane fara mesaj."""
        import threading
        self.umple(500)

        def scoate():
            with self.app_module.app.test_client() as c:
                c.post('/api/asistent/fir', json={'cine': 'asistent', 'tip': 'info', 'text': 'nou', 'loc': 'chat'}, headers=self.h(FULL))
        concurent = threading.Thread(target=scoate)
        scriere_reala = asistent._scrie_detalii

        def intercalat(id_, text):
            concurent.start()
            concurent.join(0.3)
            scriere_reala(id_, text)
        with mock.patch.object(asistent, '_scrie_detalii', intercalat):
            self.assertEqual(self.pune_detalii('m_000064', 'x').status_code, 200)
        concurent.join()
        self.assertEqual(self.randuri('fir.jsonl')[0]['id'], 'm_000065', 'mesajul a iesit din fir')
        self.assertEqual(self.pe_disc(), [])

    def test_cursa_dintre_put_si_scrierea_firului_nu_lasa_orfani(self):
        """PUT-uri pe cele mai vechi 30 de mesaje, in paralel cu 40 de mesaje noi la plafon (care le scot): la sfarsit nu
        ramane niciun fisier cu mesajul scos, oricum s-ar fi intercalat cererile."""
        import threading
        self.umple(500)
        vechi = ['m_%06x' % (i + 100) for i in range(30)]
        statusuri = []

        def pune():
            with self.app_module.app.test_client() as c:
                for _ in range(4):
                    for id_ in vechi:
                        statusuri.append(c.put('/api/asistent/fir/%s/detalii' % id_, json={'detalii': 'x' * 50},
                                               headers=self.h(FULL)).status_code)

        def scrie():
            with self.app_module.app.test_client() as c:
                for i in range(40):
                    statusuri.append(c.post('/api/asistent/fir', json={'cine': 'asistent', 'tip': 'info', 'text': 'nou %d' % i, 'loc': 'chat'},
                                            headers=self.h(FULL)).status_code)
        fire = [threading.Thread(target=pune), threading.Thread(target=scrie)]
        for f in fire:
            f.start()
        for f in fire:
            f.join()
        self.assertEqual(set(statusuri) - {200, 201, 404}, set())
        self.assertEqual(len(self.randuri('fir.jsonl')), 500)
        ramase = {r['id'] for r in self.randuri('fir.jsonl')}
        self.assertEqual([f for f in self.pe_disc() if f[:-3] not in ramase], [], 'fisier fara mesaj in fir')
        self.assertEqual(self.pe_disc(), [], 'toate cele 30 au fost scoase de cele 40 de mesaje noi')

    # ----- corectii dupa recenzie

    def test_id_din_corupt_nu_pierde_detaliile(self):
        """Un mesaj a carui linie din fir.jsonl a fost ilizibila la import (mutata in fir.jsonl.corupt) nu mai e in tabela, dar
        detaliile lui raman, in orice scriere de dupa, ca sa le gaseasca cine repara linia. Un fisier fara nicio urma in .corupt tot se matura."""
        self.umple(3)
        self.pune_detalii('m_000064', 'ale mesajului cu linia stricata')
        self.pune_detalii('m_000065', 'ale unui mesaj sanatos')
        os.makedirs(os.path.join(self.dir, 'detalii'), exist_ok=True)
        with open(os.path.join(self.dir, 'detalii', 'm_ffffff.md'), 'w') as fh:
            fh.write('orfan adevarat')
        self.scrie_randuri('fir.jsonl', self.randuri('fir.jsonl')[1:])                    # m_000064 nu mai e in tabela
        with open(os.path.join(self.dir, 'fir.jsonl.corupt'), 'wb') as fh:
            fh.write(b'{"id": "m_000064", "ts": "2026-11-21T07:00\n')                     # linia taiata, asa cum o lasa importul
        self.assertEqual(self.scrie_asistent(text='unu').status_code, 201)
        self.assertEqual(self.pe_disc(), ['m_000064.md', 'm_000065.md'], 'protejat de .corupt; orfanul fara urma a plecat')
        self.assertEqual(self.scrie_asistent(text='doi').status_code, 201)
        self.assertEqual(self.pe_disc(), ['m_000064.md', 'm_000065.md'])
        self.assertEqual(self.fisier('detalii/m_000064.md'), b'ale mesajului cu linia stricata')

    def test_corupt_ilizibil_lasa_fisierele_fara_mesaj_pe_loc(self):
        self.umple(2)
        os.makedirs(os.path.join(self.dir, 'detalii'))
        with open(os.path.join(self.dir, 'detalii', 'm_ffffff.md'), 'w') as fh:
            fh.write('x')
        os.mkdir(os.path.join(self.dir, 'fir.jsonl.corupt'))                               # open() da IsADirectoryError
        self.assertEqual(self.scrie_asistent(text='unu').status_code, 201)
        self.assertEqual(self.pe_disc(), ['m_ffffff.md'])

    def test_masina_cu_mesaj_al_lui_ion_peste_32_kb_da_413(self):
        corp = lambda **c: json.dumps(dict({'text': 'a' * 2000}, **c))                      # noqa: E731
        post = lambda data, **kw: self.client.post('/api/asistent/fir', data=data, content_type='application/json',  # noqa: E731
                                                   headers=self.h(FULL), **kw)
        gunoi = {'gunoi': 'x' * 40000}
        for nume, data in (('cine=ion', corp(cine='ion', **gunoi)), ('fara cine', corp(**gunoi)), ('cine ciudat', corp(cine='x', **gunoi)),
                           ('lista', json.dumps(['x' * 40000]))):
            with self.subTest(nume):
                r = post(data)
                self.assertEqual(r.status_code, 413, r.get_data(as_text=True))
                self.assertIn('32 KB', r.get_json()['error'])
        r = post(corp(cine='ion'))
        self.assertEqual(r.status_code, 201, 'sub 32 KB mesajul lui Ion trece si cu token de masina')
        self.assertEqual(self.noi()[0]['via'], 'masina')
        self.assertEqual(self.scrie_asistent(tip='rezultat', text='x', detalii='d' * 40000).status_code, 201,
                         'mesajul asistentului are 1 MiB')
        self.assertEqual(self.scrie_ion('x' * 40000).status_code, 413, 'dispozitivul: neschimbat')
        self.assertEqual(len(self.randuri('fir.jsonl')), 2)

    def test_masina_cu_corp_fara_content_length_aceleasi_plafoane(self):
        import io
        corp = lambda **c: json.dumps(dict({'text': 'a' * 2000, 'gunoi': 'x' * 40000}, **c)).encode()   # noqa: E731
        for cine, status in (('ion', 413), ('asistent', 400)):                             # asistentul: trece de 413, cade la campul `gunoi`
            with self.subTest(cine=cine):
                r = self.client.post('/api/asistent/fir', input_stream=io.BytesIO(corp(cine=cine, tip='info')),
                                     content_type='application/json', headers=self.h(FULL))
                self.assertEqual(r.status_code, status, r.get_data(as_text=True))
        r = self.client.post('/api/asistent/fir', input_stream=io.BytesIO(b'{"cine":"asistent","x":"' + b'a' * (1024 * 1024) + b'"}'),
                             content_type='application/json', headers=self.h(FULL))
        self.assertEqual(r.status_code, 413)

    def test_masina_corp_invalid_sau_cu_surogat_ramane_400(self):
        for data in ('nu e json', '{"cine": "asistent", "text": "a\\ud83db"}'):
            with self.subTest(data=data):
                r = self.client.post('/api/asistent/fir', data=data, content_type='application/json', headers=self.h(FULL))
                self.assertEqual(r.status_code, 400)

    def test_tmp_vechi_de_la_o_oprire_se_matura_cele_proaspete_si_straine_raman(self):
        id_ = self.mesaj_asistent(detalii='x')
        d = os.path.join(self.dir, 'detalii')
        vechi = ['m_ffffff.md.a1b2c3.tmp', id_ + '.md.0f0f0f.tmp', 'm_0123456789abcdef.md.abcdef.tmp']
        proaspete = ['m_eeeeee.md.a1b2c3.tmp']
        straine = ['m_ffffff.md.xyz.tmp', 'x.md.a1b2c3.tmp', 'm_ffffff.tmp', 'm_ffffff.md.a1b2c3.tmp.bak', id_ + '.txt']
        vechime = time.time() - 3600
        for nume in vechi + proaspete + straine:
            with open(os.path.join(d, nume), 'w') as fh:
                fh.write('x')
            if nume in vechi + straine:
                os.utime(os.path.join(d, nume), (vechime, vechime))
        self.assertEqual(self.pe_disc(), sorted([id_ + '.md'] + vechi + proaspete + straine), 'fara scriere nu se sterge nimic')
        self.assertEqual(self.scrie_ion().status_code, 201)
        self.assertEqual(self.pe_disc(), sorted([id_ + '.md'] + proaspete + straine))
        self.assertEqual(self.citeste(id_).get_json()['detalii'], 'x')

    def test_un_tmp_care_nu_se_poate_sterge_nu_strica_scrierea_firului(self):
        self.mesaj_asistent(detalii='x')
        nume = os.path.join(self.dir, 'detalii', 'm_ffffff.md.a1b2c3.tmp')
        with open(nume, 'w') as fh:
            fh.write('x')
        os.utime(nume, (time.time() - 3600,) * 2)
        with mock.patch.object(asistent, '_sterge_tmp', side_effect=PermissionError('x')):
            self.assertEqual(self.scrie_ion().status_code, 201)
        self.assertTrue(os.path.exists(nume))
        self.assertEqual(self.scrie_ion().status_code, 201)
        self.assertFalse(os.path.exists(nume))


# --------------------------------------------------------------------------- v1.3: textul live al raspunsului

class Live(Baza):
    """`PUT/GET /api/asistent/fir/<id>/live` si fluxul SSE `.../live/flux`. Ceasul fluxului (`_monoton`, `_somn`) e inlocuit
    cu unul de proba: `self.t` avanseaza doar cand fluxul „doarme”, iar `self.la(t, fn)` ruleaza `fn` cand ceasul trece de `t`
    (asa se simuleaza un PUT al asistentului in mijlocul fluxului); niciun test nu asteapta in realitate."""

    def setUp(self):
        super().setUp()
        self.t = 0.0
        self.somnuri = 0
        self.programate = []
        self.patch(asistent, '_monoton', lambda: self.t)
        self.patch(asistent, '_somn', self.somn)
        self.masina = self.app_module.app.test_client()          # al doilea client: PUT-urile din mijlocul fluxului

    def somn(self, secunde):
        self.t += secunde
        self.somnuri += 1
        gata = [p for p in self.programate if p[0] <= self.t]
        self.programate = [p for p in self.programate if p[0] > self.t]
        for _, fn in gata:
            fn()

    def la(self, t, fn):
        self.programate.append((t, fn))

    def mesaj_ion(self):
        r = self.scrie_ion()
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['id']

    def pune_live(self, id_, text='Salut', token=FULL, client=None, **camp):
        corp = {'text': text, 'gata': False}
        corp.update(camp)
        return (client or self.client).put('/api/asistent/fir/%s/live' % id_, json=corp, headers=self.h(token))

    def pune_ok(self, id_, text='Salut', **camp):
        r = self.pune_live(id_, text, **camp)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()['seq']

    def citeste(self, id_, token=DEVICE, **query):
        return self.client.get('/api/asistent/fir/%s/live' % id_, headers=self.h(token), query_string=query or None)

    def flux(self, id_, token=DEVICE, ultim=None):
        antete = self.h(token)
        if ultim is not None:
            antete['Last-Event-ID'] = str(ultim)
        return self.client.get('/api/asistent/fir/%s/live/flux' % id_, headers=antete)

    def pe_disc(self):
        d = os.path.join(self.dir, 'live')
        return sorted(os.listdir(d)) if os.path.isdir(d) else []

    @staticmethod
    def blocuri(r):
        """Blocurile unui flux (separate de o linie goala), ca liste de linii."""
        return [b.split('\n') for b in r.get_data(as_text=True).split('\n\n') if b]

    @staticmethod
    def data(bloc):
        return json.loads(next(l for l in bloc if l.startswith('data: '))[len('data: '):])

    # ----- PUT

    def test_put_scrie_fisierul_cu_seq_crescator(self):
        id_ = self.mesaj_ion()
        self.assertEqual(self.pe_disc(), [], 'directorul se creeaza doar la nevoie')
        self.assertEqual(self.pune_live(id_, 'Incep', unealta='stare').get_json(), {'seq': 1, 'oprire_ceruta': None})
        self.assertEqual(json.loads(self.fisier('live/%s.json' % id_)),
                         {'id': id_, 'text': 'Incep', 'unealta': 'stare', 'gata': False, 'seq': 1, 'la': '2026-11-22T08:00:00Z'})
        self.assertEqual(self.pune_live(id_, 'Incep si continui').get_json(), {'seq': 2, 'oprire_ceruta': None})
        self.assertEqual(self.pune_live(id_, 'Incep si continui', gata=True).get_json(), {'seq': 3, 'oprire_ceruta': None})
        scris = json.loads(self.fisier('live/%s.json' % id_))
        self.assertEqual((scris['seq'], scris['text'], scris['unealta'], scris['gata']), (3, 'Incep si continui', None, True))
        self.assertEqual(self.pe_disc(), [id_ + '.json'], 'niciun .tmp ramas')
        self.assertNotIn(b'Incep', self.fisier('fir.jsonl'), 'textul live nu intra in fir.jsonl')

    def test_o_retrimitere_inainte_de_gata_da_acelasi_text_cu_seq_mai_mare(self):
        id_ = self.mesaj_ion()
        self.assertEqual([self.pune_ok(id_, 'la fel') for _ in range(2)], [1, 2])
        self.assertEqual(self.citeste(id_).get_json()['text'], 'la fel')

    def test_text_cu_strip_gol_si_la_limita(self):
        id_ = self.mesaj_ion()
        for nume, text, asteptat in (('strip', '  \n Salut \t ', 'Salut'), ('gol', '', ''), ('doar spatii', ' \n ', ''),
                                     ('exact 65536', 'a' * 65536, 'a' * 65536),
                                     ('65536 cu spatii la capete', ' \n' + 'b' * 65536 + '\t ', 'b' * 65536)):
            with self.subTest(nume):
                self.pune_ok(id_, text)
                self.assertEqual(json.loads(self.fisier('live/%s.json' % id_))['text'], asteptat)

    def test_unealta_lipsa_null_si_goala_dau_null(self):
        id_ = self.mesaj_ion()
        for camp in ({}, {'unealta': None}, {'unealta': '  '}):
            with self.subTest(camp=camp):
                self.pune_ok(id_, **camp)
                self.assertIsNone(json.loads(self.fisier('live/%s.json' % id_))['unealta'])
        self.pune_ok(id_, unealta='x' * 80)
        self.assertEqual(json.loads(self.fisier('live/%s.json' % id_))['unealta'], 'x' * 80)

    def test_put_fara_token_401_cu_dispozitiv_403(self):
        id_ = self.mesaj_ion()
        self.assertEqual(self.pune_live(id_, token=None).status_code, 401)
        self.assertEqual(self.pune_live(id_, token='gresit').status_code, 401)
        r = self.pune_live(id_, token=DEVICE)
        self.assertEqual(r.status_code, 403)
        self.assertIn('dispozitiv', r.get_json()['error'])
        self.assertEqual(self.pe_disc(), [], 'nimic scris fara token de masina')

    def test_put_cu_sesiune_cere_csrf(self):
        id_ = self.mesaj_ion()
        self.login()
        r = self.client.put('/api/asistent/fir/%s/live' % id_, json={'text': 'x', 'gata': False})
        self.assertEqual(r.status_code, 403)
        csrf = {'X-CSRF-Token': self.client.get_cookie('csrf_token').value}
        r = self.client.put('/api/asistent/fir/%s/live' % id_, json={'text': 'x', 'gata': False}, headers=csrf)
        self.assertEqual((r.status_code, r.get_json()), (200, {'seq': 1, 'oprire_ceruta': None}))

    def test_put_pe_mesaj_inexistent_sau_al_asistentului_da_404(self):
        asistent_id = self.scrie_asistent().get_json()['id']
        for nume, id_ in (('inexistent', 'm_abcdef'), ('al asistentului', asistent_id)):
            with self.subTest(nume):
                r = self.pune_live(id_)
                self.assertEqual(r.status_code, 404)
                self.assertIn('error', r.get_json())
        self.assertEqual(self.pe_disc(), [])

    def test_put_cu_id_invalid_da_400(self):
        for id_ in ('m_zz', 'abc', 'm_12345', 'm_' + 'a' * 17, 'M_ABCDEF', 'm_abcdef.json'):
            with self.subTest(id_=id_):
                r = self.pune_live(id_)
                self.assertEqual(r.status_code, 400)
                self.assertIn('error', r.get_json())
        self.assertEqual(self.pe_disc(), [])

    def test_put_cu_corp_invalid_da_400_si_nu_atinge_fisierul(self):
        id_ = self.mesaj_ion()
        self.pune_ok(id_, 'bun')
        bun = self.fisier('live/%s.json' % id_)
        cazuri = (
            ('camp necunoscut', {'text': 'x', 'gata': False, 'extra': 1}, 'corpul.extra'),
            ('text lipseste', {'gata': False}, 'corpul.text'),
            ('text numar', {'text': 5, 'gata': False}, 'corpul.text'),
            ('text null', {'text': None, 'gata': False}, 'corpul.text'),
            ('text prea lung', {'text': 'a' * 65537, 'gata': False}, 'corpul.text'),
            ('unealta numar', {'text': 'x', 'gata': False, 'unealta': 7}, 'corpul.unealta'),
            ('unealta 81', {'text': 'x', 'gata': False, 'unealta': 'x' * 81}, 'corpul.unealta'),
            ('unealta cu control', {'text': 'x', 'gata': False, 'unealta': 'a\nb'}, 'corpul.unealta'),
            ('gata lipseste', {'text': 'x'}, 'corpul.gata'),
            ('gata text', {'text': 'x', 'gata': 'true'}, 'corpul.gata'),
            ('gata numar', {'text': 'x', 'gata': 1}, 'corpul.gata'),
            ('gata null', {'text': 'x', 'gata': None}, 'corpul.gata'),
            ('corp lista', ['x'], 'corpul'),
        )
        for nume, corp, camp in cazuri:
            with self.subTest(nume):
                r = self.client.put('/api/asistent/fir/%s/live' % id_, json=corp, headers=self.h(FULL))
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn(camp, r.get_json()['error'])
        for nume, brut in (('nu e JSON', b'{'), ('surogat izolat', b'{"text": "\\ud83d", "gata": false}'), ('gol', b'')):
            with self.subTest(nume):
                r = self.client.put('/api/asistent/fir/%s/live' % id_, data=brut, content_type='application/json',
                                    headers=self.h(FULL))
                self.assertEqual(r.status_code, 400)
        self.assertEqual(self.fisier('live/%s.json' % id_), bun)

    def test_dupa_gata_orice_put_da_409_si_fisierul_ramane(self):
        id_ = self.mesaj_ion()
        self.pune_ok(id_, 'Gata', gata=True)
        final = self.fisier('live/%s.json' % id_)
        for gata in (True, False):
            with self.subTest(gata=gata):
                r = self.pune_live(id_, 'altceva', gata=gata)
                self.assertEqual(r.status_code, 409)
                self.assertIn('error', r.get_json())
        self.assertEqual(self.fisier('live/%s.json' % id_), final)

    def test_put_cu_eroare_de_disc_da_500_si_seq_ramane(self):
        id_ = self.mesaj_ion()
        self.pune_ok(id_, 'unu')
        with mock.patch.object(asistent, '_scrie_atomic', side_effect=OSError('disc')):
            r = self.pune_live(id_, 'doi')
        self.assertEqual(r.status_code, 500)
        self.assertEqual(self.pune_live(id_, 'doi').get_json(), {'seq': 2, 'oprire_ceruta': None})

    def test_fisier_live_stricat_se_comporta_ca_lipsa(self):
        id_ = self.mesaj_ion()
        os.makedirs(os.path.join(self.dir, 'live'))
        for continut in (b'{', b'[]', b'{"seq": "3", "gata": false}', b'{"seq": 3, "gata": "nu"}', b'\xff\xfe'):
            with self.subTest(continut=continut):
                with open(os.path.join(self.dir, 'live', id_ + '.json'), 'wb') as fh:
                    fh.write(continut)
                self.assertEqual(self.citeste(id_).status_code, 404)
        self.assertEqual(self.pune_live(id_).get_json(), {'seq': 1, 'oprire_ceruta': None})

    # ----- matura

    def test_matura_sterge_fisierele_vechi_de_15_minute_la_fiecare_put(self):
        a, b = self.mesaj_ion(), self.mesaj_ion()
        os.makedirs(os.path.join(self.dir, 'live'))
        limita = ACUM.timestamp() - 900
        fisiere = {'m_0000a1.json': limita - 1,              # vechi: se sterge
                   'm_0000a2.json': limita,                  # exact 15 minute: ramane
                   'm_0000a3.json': limita + 1,              # proaspat: ramane
                   'm_0000a4.json.a1b2c3.tmp': limita - 1,   # .tmp vechi de la un proces mort: se sterge
                   'm_0000a5.json.a1b2c3.tmp': limita + 1,   # .tmp proaspat: ramane
                   'straina.json': limita - 3600,            # nu e al nostru: nu se atinge
                   'm_0000a6.json.bak': limita - 3600}
        for nume, mtime in fisiere.items():
            with open(os.path.join(self.dir, 'live', nume), 'w') as fh:
                fh.write('{}')
            os.utime(os.path.join(self.dir, 'live', nume), (mtime, mtime))
        self.pune_ok(a)
        self.assertEqual(self.pe_disc(), sorted(set(fisiere) - {'m_0000a1.json', 'm_0000a4.json.a1b2c3.tmp'} | {a + '.json'}))
        self.acum = ACUM + timedelta(seconds=901)
        self.pune_ok(b)
        self.assertEqual(self.pe_disc(), sorted(['straina.json', 'm_0000a6.json.bak', b + '.json']),
                         'la ACUM+901 s toate fisierele noastre mai vechi de ACUM+1 s cad, si cel al lui `a`; straine raman')

    def test_un_raspuns_vechi_inchis_nu_mai_blocheaza_cu_409_dupa_matura(self):
        id_ = self.mesaj_ion()
        self.pune_ok(id_, 'Gata', gata=True)
        self.assertEqual(self.pune_live(id_).status_code, 409)
        self.acum = ACUM + timedelta(seconds=901)
        self.assertEqual(self.pune_live(id_, 'din nou').get_json(), {'seq': 1, 'oprire_ceruta': None})

    def test_matura_care_nu_poate_sterge_nu_strica_put_ul(self):
        a, b = self.mesaj_ion(), self.mesaj_ion()
        self.pune_ok(a)
        self.acum = ACUM + timedelta(seconds=901)
        with mock.patch.object(os, 'remove', side_effect=PermissionError('x')):
            self.assertEqual(self.pune_live(b).status_code, 200)
        self.assertEqual(self.pe_disc(), sorted([a + '.json', b + '.json']))
        self.assertEqual(self.pune_live(b).status_code, 200)
        self.assertEqual(self.pe_disc(), [b + '.json'])

    # ----- GET (polling)

    def test_get_404_200_si_204_cu_dupa(self):
        id_ = self.mesaj_ion()
        r = self.citeste(id_)
        self.assertEqual(r.status_code, 404)
        self.assertIn('error', r.get_json())
        self.pune_ok(id_, 'Salut', unealta='stare')
        self.pune_ok(id_, 'Salut din nou')
        r = self.citeste(id_)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json(), {'id': id_, 'text': 'Salut din nou', 'unealta': None, 'gata': False, 'seq': 2,
                                        'la': '2026-11-22T08:00:00Z'})
        self.assertEqual(r.headers['Cache-Control'], 'no-store')
        for dupa, status in ((0, 200), (1, 200), (2, 204), (3, 204), (999999, 204)):
            with self.subTest(dupa=dupa):
                r = self.citeste(id_, dupa=dupa)
                self.assertEqual(r.status_code, status)
                if status == 204:
                    self.assertEqual(r.get_data(), b'')
                else:
                    self.assertEqual(r.get_json()['seq'], 2)
        self.pune_ok(id_, 'Salut din nou si inca', gata=True)
        self.assertEqual(self.citeste(id_, dupa=2).get_json()['seq'], 3)
        self.assertTrue(self.citeste(id_, dupa=2).get_json()['gata'])

    def test_get_cu_dupa_invalid_da_400_iar_dupa_fara_fisier_404(self):
        id_ = self.mesaj_ion()
        self.assertEqual(self.citeste(id_, dupa=5).status_code, 404)
        self.pune_ok(id_)
        for dupa in ('abc', '-1', '1.5', '', '1' * 10):
            with self.subTest(dupa=dupa):
                self.assertEqual(self.citeste(id_, dupa=dupa).status_code, 400)

    def test_get_cu_id_invalid_404_si_acces(self):
        id_ = self.mesaj_ion()
        self.pune_ok(id_)
        self.assertEqual(self.citeste('m_zz').status_code, 404)
        self.assertEqual(self.citeste(id_, token=None).status_code, 401)
        self.assertEqual(self.citeste(id_, token='gresit').status_code, 401)
        for token in (DEVICE, FULL):
            self.assertEqual(self.citeste(id_, token=token).status_code, 200)
        self.login()
        self.assertEqual(self.citeste(id_, token=None).status_code, 200, 'si cu sesiune')

    # ----- SSE

    def test_flux_antete_retry_si_evenimentele_pana_la_gata(self):
        id_ = self.mesaj_ion()
        self.pune_ok(id_, 'Incep', unealta='stare')
        self.la(1.0, lambda: self.pune_live(id_, 'Incep si continui', client=self.masina))
        self.la(2.0, lambda: self.pune_live(id_, 'Incep si continui pana la capat', gata=True, client=self.masina))
        r = self.flux(id_)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers['Content-Type'], 'text/event-stream; charset=utf-8')
        self.assertEqual(r.headers['Cache-Control'], 'no-cache')
        self.assertEqual(r.headers['X-Accel-Buffering'], 'no')
        blocuri = self.blocuri(r)
        self.assertEqual(blocuri[0], ['retry: 2000'])
        self.assertEqual(len(blocuri), 4, blocuri)
        self.assertEqual([b[:2] for b in blocuri[1:]], [['id: 1', 'event: live'], ['id: 2', 'event: live'], ['id: 3', 'event: live']])
        self.assertEqual([self.data(b)['seq'] for b in blocuri[1:]], [1, 2, 3])
        self.assertEqual([self.data(b)['gata'] for b in blocuri[1:]], [False, False, True])
        self.assertEqual(self.data(blocuri[1]), {'id': id_, 'text': 'Incep', 'unealta': 'stare', 'gata': False, 'seq': 1,
                                                 'la': '2026-11-22T08:00:00Z'})
        self.assertEqual(self.data(blocuri[3])['text'], 'Incep si continui pana la capat')
        self.assertIn('data: {"id":"%s","text":"Incep","unealta":"stare"' % id_, r.get_data(as_text=True), 'JSON compact')
        self.assertLess(self.t, 3.0, 'se inchide la gata, nu la plafon')
        self.assertEqual(self.programate, [])

    def test_al_doilea_flux_deodata_primeste_ocupat_si_nu_tine_workerul(self):
        id_ = self.mesaj_ion()
        self.pune_ok(id_, 'Scriu')
        loc = asistent._ia_locul_fluxului()                      # un flux deschis in alt worker
        self.assertIsNotNone(loc)
        try:
            r = self.flux(id_)
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.get_data(as_text=True), 'retry: 2000\n\nevent: ocupat\ndata: {}\n\n')
            self.assertEqual(self.somnuri, 0, 'se inchide pe loc, nu tine workerul')
        finally:
            asistent._lasa_locul_fluxului(loc)
        self.pune_ok(id_, 'Scriu tot', gata=True)
        self.assertEqual([b[0] for b in self.blocuri(self.flux(id_))], ['retry: 2000', 'id: 2'], 'locul s-a eliberat')

    def test_fluxul_terminat_isi_elibereaza_locul(self):
        id_ = self.mesaj_ion()
        self.pune_ok(id_, 'Gata', gata=True)
        for _ in range(3):
            self.assertEqual([b[0] for b in self.blocuri(self.flux(id_))], ['retry: 2000', 'id: 1'])
        loc = asistent._ia_locul_fluxului()
        self.assertIsNotNone(loc, 'dupa trei fluxuri inchise, locul e liber')
        asistent._lasa_locul_fluxului(loc)

    def test_fluxul_abandonat_de_client_elibereaza_locul(self):
        id_ = self.mesaj_ion()
        self.pune_ok(id_, 'Scriu')
        gen = asistent._flux_live(id_, 0)
        self.assertEqual(next(gen), 'retry: 2000\n\n')
        self.assertIsNone(asistent._ia_locul_fluxului(), 'cat ruleaza, locul e luat')
        gen.close()                                               # serverul inchide iteratorul cand clientul a plecat
        loc = asistent._ia_locul_fluxului()
        self.assertIsNotNone(loc)
        asistent._lasa_locul_fluxului(loc)

    def test_get_fara_fisier_404_fara_rand_de_log(self):
        id_ = self.mesaj_ion()
        with self.assertNoLogs('pif_dashboard', 'WARNING'):
            r = self.citeste(id_, dupa=0)
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.headers['Cache-Control'], 'no-store')

    def test_flux_cu_text_pe_mai_multe_randuri_ramane_un_singur_rand_data(self):
        id_ = self.mesaj_ion()
        text = 'rand 1\nrand 2\r\nrand 3   ă ș \U0001F600'
        self.pune_ok(id_, text, gata=True)
        bloc = self.blocuri(self.flux(id_))[1]
        self.assertEqual(len(bloc), 3, bloc)
        self.assertEqual(self.data(bloc)['text'], text)

    def test_flux_cu_fisier_deja_gata_trimite_evenimentul_si_se_inchide_fara_sa_doarma(self):
        id_ = self.mesaj_ion()
        self.pune_ok(id_, 'Totul', gata=True)
        blocuri = self.blocuri(self.flux(id_))
        self.assertEqual([b[0] for b in blocuri], ['retry: 2000', 'id: 1'])
        self.assertEqual(self.somnuri, 0)

    def test_flux_fara_fisier_trimite_gol_dupa_20_s(self):
        id_ = self.mesaj_ion()
        r = self.flux(id_)
        self.assertEqual(r.get_data(as_text=True), 'retry: 2000\n\n: ping\n\nevent: gol\ndata: {}\n\n',
                         'un ping la 15 s, apoi gol')
        self.assertGreaterEqual(self.t, 20.0)
        self.assertLess(self.t, 20.5)

    def test_flux_fara_fisier_dar_cu_fisier_aparut_la_timp_nu_trimite_gol(self):
        id_ = self.mesaj_ion()
        self.la(19.0, lambda: self.pune_live(id_, 'Tarziu', gata=True, client=self.masina))
        blocuri = self.blocuri(self.flux(id_))
        self.assertEqual([b[0] for b in blocuri], ['retry: 2000', ': ping', 'id: 1'])
        self.assertNotIn('gol', json.dumps(blocuri))

    def test_flux_cu_fisier_neinchis_trimite_ping_la_15_s_si_se_opreste_la_60_s(self):
        id_ = self.mesaj_ion()
        self.pune_ok(id_, 'Scriu')
        r = self.flux(id_)
        self.assertEqual(r.get_data(as_text=True).count(': ping\n\n'), 3, 'la 15, 30 si 45 s; la 60 s se inchide')
        self.assertEqual([b[0] for b in self.blocuri(r) if not b[0].startswith(':')], ['retry: 2000', 'id: 1'])
        self.assertGreaterEqual(self.t, 60.0)
        self.assertLess(self.t, 60.5)

    def test_un_eveniment_reseteaza_numaratoarea_pingului(self):
        id_ = self.mesaj_ion()
        self.pune_ok(id_, 'Scriu')
        self.la(10.0, lambda: self.pune_live(id_, 'Scriu mai mult', client=self.masina))
        self.la(25.0, lambda: self.pune_live(id_, 'Scriu si mai mult', gata=True, client=self.masina))
        blocuri = self.blocuri(self.flux(id_))
        self.assertEqual([b[0] for b in blocuri], ['retry: 2000', 'id: 1', 'id: 2', 'id: 3'],
                         'ultimul eveniment la 10 s, urmatorul la 25 s: sub 15 s intre ele, deci niciun ping')

    def test_last_event_id_nu_retrimite_ce_stie_clientul(self):
        id_ = self.mesaj_ion()
        for text in ('unu', 'doi', 'trei'):
            self.pune_ok(id_, text)
        for ultim in (None, 0, 2, 'abc', '-1', ''):
            with self.subTest(ultim=ultim):
                self.t = 0.0
                ids = [self.data(b)['seq'] for b in self.blocuri(self.flux(id_, ultim=ultim)) if b[0].startswith('id: ')]
                self.assertEqual(ids, [3], 'un Last-Event-ID care nu e intreg nu se ia in seama')
        self.t = 0.0
        r = self.flux(id_, ultim=3)
        self.assertEqual([b[0] for b in self.blocuri(r)], ['retry: 2000'] + [': ping'] * 3, 'clientul are deja seq 3')
        self.assertGreaterEqual(self.t, 60.0, 'raspunsul nu e gata, deci fluxul asteapta pana la plafon')

    def test_last_event_id_si_un_seq_nou_in_timpul_fluxului(self):
        id_ = self.mesaj_ion()
        for text in ('unu', 'doi', 'trei'):
            self.pune_ok(id_, text)
        self.la(1.0, lambda: self.pune_live(id_, 'patru', gata=True, client=self.masina))
        blocuri = self.blocuri(self.flux(id_, ultim=3))
        self.assertEqual([b[0] for b in blocuri], ['retry: 2000', 'id: 4'])
        self.assertEqual(self.data(blocuri[1])['text'], 'patru')

    def test_reconectare_dupa_gata_primit_da_204_care_opreste_reconectarea(self):
        id_ = self.mesaj_ion()
        self.pune_ok(id_, 'unu')
        self.pune_ok(id_, 'doi', gata=True)
        for ultim in (2, 3, 99):
            with self.subTest(ultim=ultim):
                r = self.flux(id_, ultim=ultim)
                self.assertEqual((r.status_code, r.get_data()), (204, b''))
        r = self.flux(id_, ultim=1)
        self.assertEqual(r.status_code, 200)
        self.assertEqual([b[0] for b in self.blocuri(r)], ['retry: 2000', 'id: 2'])

    def test_flux_cu_sesiune_fara_bearer(self):
        id_ = self.mesaj_ion()
        self.pune_ok(id_, 'Salut', gata=True)
        self.assertEqual(self.flux(id_, token=None).status_code, 401)
        self.login()
        r = self.flux(id_, token=None)
        self.assertEqual(r.status_code, 200)
        self.assertEqual([b[0] for b in self.blocuri(r)], ['retry: 2000', 'id: 1'])

    def test_flux_acces_si_id_invalid(self):
        id_ = self.mesaj_ion()
        self.assertEqual(self.flux(id_, token='gresit').status_code, 401)
        r = self.flux(id_, token=FULL)
        self.assertEqual((r.status_code, r.get_data(as_text=True)), (200, 'retry: 2000\n\n: ping\n\nevent: gol\ndata: {}\n\n'))
        r = self.flux('m_zz')
        self.assertEqual(r.status_code, 404)
        self.assertIn('error', r.get_json())

    def test_flux_citeste_fisierul_la_250_ms(self):
        id_ = self.mesaj_ion()
        self.flux(id_).get_data()
        self.assertEqual(self.somnuri, 80, '20 s / 0,25 s')

    def test_o_eroare_de_citire_in_flux_nu_il_opreste(self):
        id_ = self.mesaj_ion()
        self.pune_ok(id_, 'Salut', gata=True)
        citeste = asistent._citeste_live
        apeluri = []

        def capricios(i):
            apeluri.append(i)
            if len(apeluri) == 2:                          # primul apel e cel din ruta, al doilea (primul din generator) cade
                raise PermissionError('os.replace in curs')
            return citeste(i)
        with mock.patch.object(asistent, '_citeste_live', capricios):
            blocuri = self.blocuri(self.flux(id_))
        self.assertEqual([b[0] for b in blocuri], ['retry: 2000', 'id: 1'])
        self.assertEqual(self.somnuri, 1, 'un singur ciclu a esuat; apoi fisierul se citeste si fluxul se inchide la gata')


# --------------------------------------------------------------------------- v1.7

JPEG = b'\xff\xd8\xff\xe0\x00\x10JFIF' + b'j' * 200
PNG = b'\x89PNG\r\n\x1a\n' + b'p' * 200
WEBP = b'RIFF\x24\x00\x00\x00WEBPVP8 ' + b'w' * 200
PDF = b'%PDF-1.4\n' + b'd' * 200 + b'\n%%EOF\n'
EXEMPLE = {'image/jpeg': (JPEG, 'jpg'), 'image/png': (PNG, 'png'), 'image/webp': (WEBP, 'webp'), 'application/pdf': (PDF, 'pdf')}


class PasiV17(Baza):
    """v1.7: `pasi` si `durata_s` pe mesajul asistentului."""

    PASI = [{'unealta': 'Read', 'eticheta': 'a citit fault-codes.md'}, {'unealta': 'Grep', 'eticheta': 'a cautat F30011'}]

    def test_pasii_si_durata_se_stocheaza_si_se_intorc_in_get(self):
        for tip in ('raspuns', 'info', 'rezultat'):
            with self.subTest(tip=tip):
                r = self.scrie_asistent(tip=tip, pasi=self.PASI, durata_s=42)
                self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
                rand = self.randuri('fir.jsonl')[-1]
                self.assertEqual((rand['pasi'], rand['durata_s']), (self.PASI, 42))
                m = self.vedere()['fir'][-1]
                self.assertEqual((m['pasi'], m['durata_s']), (self.PASI, 42))
                self.acum += timedelta(minutes=2)

    def test_fara_pasi_get_da_lista_goala_si_null(self):
        self.scrie_asistent(tip='raspuns')
        self.scrie_ion()
        for m in self.vedere()['fir']:
            self.assertEqual((m['pasi'], m['durata_s']), ([], None), m['cine'])
        for m in self.noi():
            self.assertEqual((m['pasi'], m['durata_s']), ([], None))

    def test_null_si_lista_goala_sunt_valide(self):
        self.assertEqual(self.scrie_asistent(tip='rezultat', pasi=None, durata_s=None).status_code, 201)
        r = self.scrie_asistent(tip='rezultat', pasi=[], durata_s=0)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        m = self.vedere()['fir'][-1]
        self.assertEqual((m['pasi'], m['durata_s']), ([], 0))

    def test_spatiile_de_la_capete_se_taie(self):
        self.assertEqual(self.scrie_asistent(tip='info', pasi=[{'unealta': ' Bash ', 'eticheta': '  a rulat testul\t'}]).status_code, 201)
        self.assertEqual(self.vedere()['fir'][-1]['pasi'], [{'unealta': 'Bash', 'eticheta': 'a rulat testul'}])

    def test_limitele(self):
        pas = {'unealta': 'u' * 80, 'eticheta': 'e' * 120}
        r = self.scrie_asistent(tip='rezultat', pasi=[pas] * 30, durata_s=86400)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual(len(self.vedere()['fir'][-1]['pasi']), 30)
        cazuri = (('31 de pasi', {'pasi': [pas] * 31}, 'corpul.pasi'),
                  ('unealta 81', {'pasi': [dict(pas, unealta='u' * 81)]}, 'corpul.pasi[0].unealta'),
                  ('eticheta 121', {'pasi': [dict(pas, eticheta='e' * 121)]}, 'corpul.pasi[0].eticheta'),
                  ('durata 86401', {'durata_s': 86401}, 'corpul.durata_s'),
                  ('durata -1', {'durata_s': -1}, 'corpul.durata_s'))
        for nume, camp, cale in cazuri:
            with self.subTest(nume):
                r = self.scrie_asistent(tip='rezultat', **camp)
                self.assertEqual(r.status_code, 400)
                self.assertIn(cale, r.get_json()['error'])

    def test_pasi_invalizi_dau_400_cu_calea_si_nu_scriu_nimic(self):
        cazuri = (('nu e lista', {'pasi': 'Read'}, 'corpul.pasi'),
                  ('pasul nu e obiect', {'pasi': ['Read']}, 'corpul.pasi[0]'),
                  ('camp necunoscut', {'pasi': [{'unealta': 'a', 'eticheta': 'b', 'durata': 1}]}, 'corpul.pasi[0].durata'),
                  ('fara unealta', {'pasi': [{'eticheta': 'b'}]}, 'corpul.pasi[0].unealta'),
                  ('fara eticheta', {'pasi': [self.PASI[0], {'unealta': 'a'}]}, 'corpul.pasi[1].eticheta'),
                  ('unealta goala', {'pasi': [{'unealta': '  ', 'eticheta': 'b'}]}, 'corpul.pasi[0].unealta'),
                  ('eticheta goala', {'pasi': [{'unealta': 'a', 'eticheta': ''}]}, 'corpul.pasi[0].eticheta'),
                  ('unealta numar', {'pasi': [{'unealta': 5, 'eticheta': 'b'}]}, 'corpul.pasi[0].unealta'),
                  ('control in eticheta', {'pasi': [{'unealta': 'a', 'eticheta': 'x\ny'}]}, 'corpul.pasi[0].eticheta'),
                  ('control in unealta', {'pasi': [{'unealta': 'a\x00', 'eticheta': 'b'}]}, 'corpul.pasi[0].unealta'),
                  ('durata text', {'durata_s': '5'}, 'corpul.durata_s'),
                  ('durata bool', {'durata_s': True}, 'corpul.durata_s'),
                  ('durata zecimala', {'durata_s': 1.5}, 'corpul.durata_s'))
        for nume, camp, cale in cazuri:
            with self.subTest(nume):
                r = self.scrie_asistent(tip='rezultat', **camp)
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn(cale, r.get_json()['error'])
        self.assertEqual(self.randuri('fir.jsonl'), [])

    def test_alte_tipuri_de_mesaj_nu_primesc_pasi_si_nici_durata(self):
        for tip, extra in (('brief', {}), ('alerta', {}),   # `lucreaza` poarta `pasi` din v1.17 (clasa PasiLucruV117)
                           ('intrebare', {'optiuni': [{'id': 'da', 'eticheta': 'Da'}]}),
                           ('asteapta', {'optiuni': [{'id': 'da', 'eticheta': 'Da'}]})):
            for camp in ({'pasi': self.PASI}, {'durata_s': 5}, {'pasi': []}):
                with self.subTest(tip=tip, camp=list(camp)):
                    r = self.scrie_asistent(tip=tip, **extra, **camp)
                    self.assertEqual(r.status_code, 400)
                    self.assertIn('corpul.%s' % list(camp)[0], r.get_json()['error'])
        self.assertEqual(self.randuri('fir.jsonl'), [])

    def test_mesajul_lui_ion_nu_are_pasi(self):
        for camp in ({'pasi': self.PASI}, {'durata_s': 3}):
            r = self.scrie_ion(**camp)
            self.assertEqual(r.status_code, 400)
            self.assertIn('camp necunoscut', r.get_json()['error'])

    def test_dispozitivul_nu_scrie_ca_asistent_nici_cu_pasi(self):
        r = self.scrie_asistent(token=DEVICE, tip='rezultat', pasi=self.PASI)
        self.assertEqual(r.status_code, 403)

    def test_pasii_apar_si_in_get_cu_tokenul_de_masina(self):
        self.scrie_asistent(tip='rezultat', pasi=self.PASI, durata_s=7)
        self.assertEqual(self.vedere(FULL)['fir'][-1]['pasi'], self.PASI)


class OprireV17(Baza):
    """v1.7: butonul Stop. `POST/GET /api/asistent/fir/<id>/oprire`."""

    def ion(self):
        r = self.scrie_ion()
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['id']

    def opreste(self, id_, token=DEVICE, **extra):
        return self.client.post('/api/asistent/fir/%s/oprire' % id_, headers=self.h(token), **extra)

    def citeste(self, id_, token=FULL):
        return self.client.get('/api/asistent/fir/%s/oprire' % id_, headers=self.h(token))

    def mesaj(self, id_):
        return next(m for m in self.vedere()['fir'] if m['id'] == id_)

    def test_cererea_pe_un_mesaj_nou_da_202_si_se_stocheaza(self):
        id_ = self.ion()
        self.acum += timedelta(seconds=30)
        r = self.opreste(id_)
        self.assertEqual((r.status_code, r.get_json()), (202, {'id': id_, 'oprire_ceruta': '2026-11-22T08:00:30Z'}))
        self.assertEqual(self.randuri('fir.jsonl')[0]['oprire_ceruta'], '2026-11-22T08:00:30Z')
        m = self.mesaj(id_)
        self.assertEqual((m['oprire_ceruta'], m['stare']), ('2026-11-22T08:00:30Z', 'nou'), 'starea o schimba doar asistentul')
        self.assertEqual(self.noi()[0]['oprire_ceruta'], '2026-11-22T08:00:30Z')

    def test_put_live_spune_asistentului_ca_s_a_cerut_oprirea(self):
        id_ = self.ion()
        put = lambda: self.client.put('/api/asistent/fir/%s/live' % id_, json={'text': 'Incep', 'gata': False}, headers=self.h(FULL))
        self.assertEqual(put().get_json(), {'seq': 1, 'oprire_ceruta': None})
        self.assertEqual(self.opreste(id_).status_code, 202)
        self.assertEqual(put().get_json(), {'seq': 2, 'oprire_ceruta': '2026-11-22T08:00:00Z'})

    def test_cererea_pe_un_mesaj_preluat_da_202(self):
        id_ = self.ion()
        self.assertEqual(self.stare(id_, 'preluat').status_code, 200)
        r = self.opreste(id_)
        self.assertEqual(r.status_code, 202, r.get_data(as_text=True))
        self.assertEqual(self.mesaj(id_)['stare'], 'preluat')
        self.assertEqual(self.citeste(id_).get_json()['oprire_ceruta'], '2026-11-22T08:00:00Z')

    def test_a_doua_cerere_pastreaza_primul_moment(self):
        id_ = self.ion()
        prima = self.opreste(id_).get_json()
        continut = self.fisier('fir.jsonl')
        self.acum += timedelta(minutes=5)
        r = self.opreste(id_, token=FULL)
        self.assertEqual((r.status_code, r.get_json()), (202, prima))
        self.assertEqual(self.fisier('fir.jsonl'), continut, 'a doua cerere nu rescrie firul')

    def test_se_poate_cere_cu_sesiune_dispozitiv_si_masina(self):
        for token in (DEVICE, FULL):
            with self.subTest(token=token):
                self.assertEqual(self.opreste(self.ion(), token=token).status_code, 202)
                self.acum += timedelta(minutes=2)
        id_ = self.ion()
        self.login()
        self.assertEqual(self.client.post('/api/asistent/fir/%s/oprire' % id_).status_code, 403, 'sesiunea cere CSRF')
        csrf = {'X-CSRF-Token': self.client.get_cookie('csrf_token').value}
        r = self.client.post('/api/asistent/fir/%s/oprire' % id_, headers=csrf)
        self.assertEqual(r.status_code, 202, r.get_data(as_text=True))

    def test_fara_token_401_si_nimic_scris(self):
        id_ = self.ion()
        for token in (None, 'gresit'):
            self.assertEqual(self.opreste(id_, token=token).status_code, 401)
        self.assertNotIn('oprire_ceruta', self.randuri('fir.jsonl')[0])

    def test_mesaj_terminat_da_409_si_nu_scrie_nimic(self):
        for stare in ('gata', 'eroare'):
            with self.subTest(stare=stare):
                id_ = self.ion()
                self.assertEqual(self.stare(id_, stare).status_code, 200)
                r = self.opreste(id_)
                self.assertEqual(r.status_code, 409)
                self.assertIn(stare, r.get_json()['error'])
                self.assertIsNone(self.mesaj(id_)['oprire_ceruta'])
                self.acum += timedelta(minutes=2)

    def test_mesajul_asistentului_da_409(self):
        id_ = self.scrie_asistent().get_json()['id']
        r = self.opreste(id_)
        self.assertEqual(r.status_code, 409)
        self.assertIn('nu e al lui Ion', r.get_json()['error'])
        self.assertIsNone(self.mesaj(id_)['oprire_ceruta'])

    def test_id_necunoscut_sau_invalid_da_404(self):
        self.ion()
        for id_ in ('m_ffffff', 'x', 'm_zz', 'm_1', '..', 'm_' + 'a' * 17):
            with self.subTest(id=id_):
                self.assertEqual(self.opreste(id_).status_code, 404)
                self.assertEqual(self.citeste(id_).status_code, 404)

    def test_eroare_de_disc_da_500_fara_moment_stocat(self):
        id_ = self.ion()
        with self.comit_pica():
            self.assertEqual(self.opreste(id_).status_code, 500)
        self.assertNotIn('oprire_ceruta', self.randuri('fir.jsonl')[0])

    def test_get_fara_cerere_da_null_si_cu_cerere_momentul(self):
        id_ = self.ion()
        r = self.citeste(id_)
        self.assertEqual((r.status_code, r.get_json()), (200, {'id': id_, 'oprire_ceruta': None}))
        self.opreste(id_)
        self.assertEqual(self.citeste(id_).get_json(), {'id': id_, 'oprire_ceruta': '2026-11-22T08:00:00Z'})
        self.assertEqual(self.stare(id_, 'gata').status_code, 200)
        self.assertEqual(self.citeste(id_).get_json()['oprire_ceruta'], '2026-11-22T08:00:00Z', 'dupa gata tot se citeste')

    def test_get_doar_masina_si_sesiune(self):
        id_ = self.ion()
        self.assertEqual(self.citeste(id_, token=None).status_code, 401)
        r = self.citeste(id_, token=DEVICE)
        self.assertEqual(r.status_code, 403)
        self.assertIn('dispozitiv', r.get_json()['error'])
        self.login()
        self.assertEqual(self.client.get('/api/asistent/fir/%s/oprire' % id_).status_code, 200, 'sesiunea trece, ca la fir/noi')

    def test_get_pe_mesajul_asistentului_da_409(self):
        id_ = self.scrie_asistent().get_json()['id']
        self.assertEqual(self.citeste(id_).status_code, 409)

    def test_mesajele_lui_ion_fara_cerere_au_null_in_get_si_cele_ale_asistentului_la_fel(self):
        self.ion()
        self.scrie_asistent()
        self.assertEqual([m['oprire_ceruta'] for m in self.vedere()['fir']], [None, None])

    def test_o_cerere_nu_atinge_celelalte_mesaje(self):
        a, b = self.ion(), None
        self.acum += timedelta(minutes=2)
        b = self.ion()
        self.opreste(a)
        self.assertEqual([m['oprire_ceruta'] for m in self.vedere()['fir']], ['2026-11-22T08:02:00Z', None])
        self.assertEqual(b, self.vedere()['fir'][1]['id'])


class AtasamenteV17(Baza):
    """v1.7: `POST /api/asistent/atasamente`, `GET .../atasamente/<id>` si `atasamente` pe mesajul lui Ion."""

    def dir_at(self):
        return os.path.join(self.dir, 'atasamente')

    def pe_disc(self):
        """Fisierele de DATE din `atasamente/` (fara sidecar-ul `<id>.json` din v1.13; acela are testele lui in `FisiereV113`)."""
        return [n for n in self.tot_pe_disc() if not n.endswith('.json')]

    def tot_pe_disc(self):
        return sorted(os.listdir(self.dir_at())) if os.path.isdir(self.dir_at()) else []

    def urca(self, octeti=JPEG, tip='image/jpeg', nume='poza.jpg', token=DEVICE, camp='fisier', client=None, **extra):
        return (client or self.client).post('/api/asistent/atasamente', headers=self.h(token), content_type='multipart/form-data',
                                            data={camp: (io.BytesIO(octeti), nume, tip)}, **extra)

    def urca_ok(self, octeti=JPEG, tip='image/jpeg', **kw):
        r = self.urca(octeti, tip, **kw)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['id']

    def citeste(self, id_, token=DEVICE):
        r = self.client.get('/api/asistent/atasamente/%s' % id_, headers=self.h(token))
        r.get_data()
        r.close()                                         # send_file tine fisierul deschis pana la close()
        return r

    # ----- urcarea

    def test_fiecare_tip_se_accepta_si_se_stocheaza_cu_extensia_lui(self):
        for tip, (octeti, ext) in EXEMPLE.items():
            with self.subTest(tip=tip):
                r = self.urca(octeti, tip, nume='x.' + ext)
                self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
                corp = r.get_json()
                self.assertEqual(sorted(corp), ['id', 'marime', 'nume', 'sha256', 'tip'])
                self.assertRegex(corp['id'], r'^a_[0-9a-f]{12}$')
                self.assertEqual((corp['tip'], corp['marime']), (tip, len(octeti)))
                cale = os.path.join(self.dir_at(), '%s.%s' % (corp['id'], ext))
                with open(cale, 'rb') as fh:
                    self.assertEqual(fh.read(), octeti)
                self.assertEqual(stat.S_IMODE(os.stat(cale).st_mode), 0o600)
        self.assertEqual(len(self.pe_disc()), 4)
        self.assertEqual(len(self.tot_pe_disc()), 8, 'cate un `.json` langa fiecare fisier de date')
        self.assertEqual([n for n in self.tot_pe_disc() if n.endswith('.tmp')], [], 'scriere atomica: niciun .tmp ramas')

    def test_numele_trimis_de_client_nu_da_numele_de_pe_disc(self):
        # v1.13: numele se pastreaza (curatat) in `<id>.json`, dar pe disc fisierul ramane `<id>.<ext>`: nicio cale din nume nu ajunge pe disc
        r = self.urca(nume='../../etc/passwd.jpg')
        self.assertEqual(r.status_code, 201)
        id_ = r.get_json()['id']
        self.assertEqual(self.pe_disc(), [id_ + '.jpg'])
        self.assertEqual(r.get_json()['nume'], 'passwd.jpg')

    def test_doua_urcari_dau_doua_id_uri(self):
        a, b = self.urca_ok(), self.urca_ok()
        self.assertNotEqual(a, b)
        self.assertEqual(len(self.pe_disc()), 2)

    def test_tokenurile(self):
        self.assertEqual(self.urca(token=None).status_code, 401)
        self.assertEqual(self.urca(token='gresit').status_code, 401)
        self.assertEqual(self.pe_disc(), [], 'fara token nu se scrie nimic')
        for token in (DEVICE, FULL):
            with self.subTest(token=token):
                self.assertEqual(self.urca(token=token).status_code, 201)
        self.login()
        r = self.urca(token=None)
        self.assertEqual(r.status_code, 403, 'sesiunea cere CSRF')
        csrf = {'X-CSRF-Token': self.client.get_cookie('csrf_token').value}
        r = self.client.post('/api/asistent/atasamente', headers=csrf, content_type='multipart/form-data',
                             data={'fisier': (io.BytesIO(PNG), 'a.png', 'image/png')})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual(len(self.pe_disc()), 3)

    def test_tipul_se_hotaraste_dupa_octeti_nu_dupa_ce_zice_clientul(self):
        html = b'<html><script>alert(1)</script></html>'
        cazuri = (('html declarat jpeg', html, 'image/jpeg'), ('html declarat pdf', html, 'application/pdf'),
                  ('jpeg declarat html', JPEG, 'text/html'), ('jpeg declarat svg', JPEG, 'image/svg+xml'),
                  ('pdf declarat quicktime', PDF, 'video/quicktime'), ('riff fara webp', b'RIFF\x24\x00\x00\x00AVI LIST' + b'x' * 50, 'image/webp'),
                  ('png trunchiat', b'\x89PNG\r\n', 'image/png'), ('un singur octet', b'\xff', 'image/jpeg'),
                  ('pdf fara antet, cu NUL', b'x%PDF-1.4\x00', 'application/pdf'), ('gif trunchiat, cu NUL', b'GIF89\x00', 'image/gif'))
        for nume, octeti, tip in cazuri:
            with self.subTest(nume):
                r = self.urca(octeti, tip)
                self.assertEqual(r.status_code, 415, r.get_data(as_text=True))
        self.assertEqual(self.pe_disc(), [])

    def test_tip_declarat_neutru_sau_gresit_dar_permis_trece_cu_tipul_din_octeti(self):
        for octeti, declarat, asteptat in ((PNG, 'application/octet-stream', 'image/png'), (JPEG, 'image/jpg', 'image/jpeg'),
                                           (WEBP, 'image/jpeg', 'image/webp'), (PDF, 'application/octet-stream', 'application/pdf')):
            with self.subTest(declarat=declarat, asteptat=asteptat):
                r = self.urca(octeti, declarat)
                self.assertEqual((r.status_code, r.get_json()['tip']), (201, asteptat), r.get_data(as_text=True))
                self.assertEqual(self.citeste(r.get_json()['id']).content_type, asteptat)

    def test_lipsa_campului_fisier_gol_sau_corp_gresit_dau_400(self):
        self.assertEqual(self.urca(camp='altceva').status_code, 400)
        self.assertEqual(self.urca(b'').status_code, 400)
        r = self.client.post('/api/asistent/atasamente', json={'fisier': 'x'}, headers=self.h(DEVICE))
        self.assertEqual(r.status_code, 400)
        r = self.client.post('/api/asistent/atasamente', headers=self.h(DEVICE))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.pe_disc(), [])

    def test_marimea_la_limita_trece_si_peste_ea_da_413(self):
        la_limita = JPEG + b'0' * (10 * 1024 * 1024 - len(JPEG))
        self.assertEqual(len(la_limita), 10 * 1024 * 1024)
        id_ = self.urca_ok(la_limita)
        self.assertEqual(os.path.getsize(os.path.join(self.dir_at(), id_ + '.jpg')), 10 * 1024 * 1024)
        r = self.urca(la_limita + b'0')
        self.assertEqual(r.status_code, 413, r.get_data(as_text=True))
        self.assertIn('10 MB', r.get_json()['error'])
        self.assertEqual(self.pe_disc(), [id_ + '.jpg'], 'respinsul nu lasa nimic pe disc')

    def test_un_corp_mult_peste_limita_da_413_inainte_sa_fie_citit(self):
        r = self.urca(JPEG + b'0' * (11 * 1024 * 1024))
        self.assertEqual(r.status_code, 413)
        self.assertEqual(self.pe_disc(), [])

    def test_fara_content_length_limita_tot_se_aplica(self):
        limita = asistent.MAX_ATASAMENT + asistent.MARGINA_MULTIPART
        antet = b'--X\r\nContent-Disposition: form-data; name="fisier"; filename="a.jpg"\r\nContent-Type: image/jpeg\r\n\r\n'
        corp = antet + JPEG + b'0' * (limita + 10) + b'\r\n--X--\r\n'
        r = self.client.post('/api/asistent/atasamente', headers=self.h(DEVICE), input_stream=io.BytesIO(corp),
                             content_type='multipart/form-data; boundary=X')
        self.assertEqual(r.status_code, 413, r.get_data(as_text=True))
        self.assertEqual(self.pe_disc(), [])

    def test_plafonul_de_32_kb_al_corpurilor_json_nu_se_aplica(self):
        self.assertGreater(100 * 1024, asistent.MAX_CORP)
        self.assertEqual(self.urca(JPEG + b'0' * (100 * 1024)).status_code, 201)

    def test_a_21_a_incarcare_pe_ora_da_429_cu_retry_after(self):
        for i in range(20):
            self.urca_ok()
            self.acum += timedelta(seconds=10)
        r = self.urca()                                   # prima a fost la 08:00:00, acum e 08:03:20
        self.assertEqual(r.status_code, 429, r.get_data(as_text=True))
        self.assertEqual(r.headers['Retry-After'], str(3600 - 200 + 1))
        self.assertEqual(len(self.pe_disc()), 20)
        self.acum += timedelta(seconds=3401)             # iese din fereastra prima incarcare
        self.urca_ok()
        self.assertEqual(self.urca().status_code, 429, 'se elibereaza cate un loc, nu 20')

    def test_cererile_respinse_nu_consuma_din_limita(self):
        for _ in range(25):
            self.assertEqual(self.urca(b'nu e poza\x00', 'image/jpeg').status_code, 415)
        for _ in range(20):
            self.urca_ok()
        self.assertEqual(self.urca().status_code, 429)

    def test_limita_e_comuna_tuturor_tokenurilor(self):
        for i in range(20):
            self.urca_ok(token=DEVICE if i % 2 else FULL)
        self.assertEqual(self.urca(token=FULL).status_code, 429)
        self.assertEqual(self.urca(token=DEVICE).status_code, 429)

    def test_eroare_de_disc_da_500_si_nu_lasa_fisiere(self):
        with mock.patch.object(asistent, '_scrie_atomic', side_effect=OSError('disc plin')):
            self.assertEqual(self.urca().status_code, 500)
        self.assertEqual(self.pe_disc(), [])

    # ----- citirea

    def test_get_da_fisierul_cu_tipul_si_antetele_cerute(self):
        for tip, (octeti, ext) in EXEMPLE.items():
            with self.subTest(tip=tip):
                id_ = self.urca_ok(octeti, tip)
                r = self.citeste(id_)
                self.assertEqual(r.status_code, 200)
                self.assertEqual(r.get_data(), octeti)
                self.assertEqual(r.content_type, tip)
                self.assertEqual(r.headers['Cache-Control'], 'private, max-age=86400')
                self.assertEqual(r.headers['X-Content-Type-Options'], 'nosniff')
                self.assertEqual(r.headers['Content-Disposition'], "inline; filename*=UTF-8''poza.%s" % ext)

    def test_get_cu_orice_fel_de_token(self):
        id_ = self.urca_ok()
        self.assertEqual(self.citeste(id_, token=None).status_code, 401)
        self.assertEqual(self.citeste(id_, token='gresit').status_code, 401)
        for token in (DEVICE, FULL):
            self.assertEqual(self.citeste(id_, token=token).status_code, 200)
        self.login()
        r = self.client.get('/api/asistent/atasamente/%s' % id_)
        self.assertEqual(r.status_code, 200)
        r.close()

    def test_get_conditional_da_304(self):
        id_ = self.urca_ok()
        etag = self.citeste(id_).headers['ETag']
        r = self.client.get('/api/asistent/atasamente/%s' % id_, headers=dict(self.h(DEVICE), **{'If-None-Match': etag}))
        self.assertEqual(r.status_code, 304)
        r.close()

    def test_get_cu_range_da_206(self):
        id_ = self.urca_ok(PDF, 'application/pdf')
        r = self.client.get('/api/asistent/atasamente/%s' % id_, headers=dict(self.h(DEVICE), Range='bytes=0-4'))
        self.assertEqual((r.status_code, r.get_data()), (206, b'%PDF-'))
        r.close()

    def test_get_necunoscut_sau_cu_id_gresit_da_404(self):
        self.urca_ok()
        os.makedirs(self.dir_at(), exist_ok=True)
        for nume in ('a_000000000000.svg', 'a_000000000001.html', 'a_000000000002.json', 'secret.jpg'):
            with open(os.path.join(self.dir_at(), nume), 'wb') as fh:
                fh.write(JPEG)
        with open(os.path.join(self.dir, 'fir.jsonl'), 'wb') as fh:
            fh.write(b'')
        for id_ in ('a_ffffffffffff', 'a_000000000000', 'a_000000000001', 'secret', '..', 'a_abc', 'a_' + 'f' * 13, 'a_' + 'F' * 12,
                    'a_ffffffffffff.jpg', '%2e%2e', 'a_ffffffffffff%00', '..%2Ffir.jsonl', '%2e%2e%2f%2e%2e%2fapp.py', 'm_abcdef'):
            with self.subTest(id=id_):
                self.assertEqual(self.citeste(id_).status_code, 404)

    def test_get_nu_iese_din_director_nici_cu_o_legatura_in_id(self):
        # `a_<12 hex>` ramane singura forma: nu exista nicio cale prin care id-ul sa contina separatori
        self.assertIsNone(asistent._gaseste_atasament('../fir'))
        self.assertIsNone(asistent._gaseste_atasament('a_000000000000/../../x'))
        self.assertIsNone(asistent._gaseste_atasament(None))
        self.assertIsNone(asistent._gaseste_atasament(5))

    def test_fisierul_ramane_dupa_ce_mesajul_a_fost_scris(self):
        id_ = self.urca_ok()
        self.assertEqual(self.scrie_ion('Ce scrie aici?', atasamente=[id_]).status_code, 201)
        self.assertEqual(self.citeste(id_).status_code, 200)

    # ----- pe mesajul lui Ion

    def test_mesajul_cu_atasamente_se_stocheaza_si_se_intoarce(self):
        a, b = self.urca_ok(), self.urca_ok(PDF, 'application/pdf')
        r = self.scrie_ion('Ce scrie aici?', atasamente=[a, b])
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual(self.randuri('fir.jsonl')[0]['atasamente'], [a, b])
        self.assertEqual(self.vedere()['fir'][0]['atasamente'], [a, b])
        self.assertEqual(self.noi()[0]['atasamente'], [a, b])
        self.assertEqual(self.noi()[0]['text'], 'Ce scrie aici?')

    def test_fara_atasamente_get_da_lista_goala(self):
        self.scrie_ion()
        self.scrie_asistent()
        self.assertEqual([m['atasamente'] for m in self.vedere()['fir']], [[], []])
        self.assertEqual(self.noi()[0]['atasamente'], [])

    def test_null_inseamna_fara(self):
        self.assertEqual(self.scrie_ion(atasamente=None).status_code, 201)
        self.assertEqual(self.noi()[0]['atasamente'], [])

    def test_patru_la_limita_cinci_sau_zero_dau_400(self):
        ids = [self.urca_ok() for _ in range(5)]
        self.assertEqual(self.scrie_ion(atasamente=ids[:4]).status_code, 201)
        for nume, valoare in (('cinci', ids), ('zero', [])):
            with self.subTest(nume):
                r = self.scrie_ion(atasamente=valoare)
                self.assertEqual(r.status_code, 400)
                self.assertIn('corpul.atasamente', r.get_json()['error'])
        self.assertEqual(len(self.randuri('fir.jsonl')), 1)

    def test_atasament_inexistent_sau_id_invalid_da_400_cu_calea(self):
        bun = self.urca_ok()
        cazuri = (('inexistent', [bun, 'a_ffffffffffff'], 'corpul.atasamente[1]: atasament necunoscut'),
                  ('format gresit', ['a_xyz'], 'corpul.atasamente[0]'), ('traversal', ['../fir'], 'corpul.atasamente[0]'),
                  ('numar', [5], 'corpul.atasamente[0]'), ('duplicat', [bun, bun], 'corpul.atasamente[1]: duplicat'),
                  ('nu e lista', bun, 'corpul.atasamente'), ('obiect', {'id': bun}, 'corpul.atasamente'))
        for nume, valoare, asteptat in cazuri:
            with self.subTest(nume):
                r = self.scrie_ion(atasamente=valoare)
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn(asteptat, r.get_json()['error'])
        self.assertEqual(self.randuri('fir.jsonl'), [], 'niciun mesaj scris')

    def test_mesajul_cere_tot_text(self):
        id_ = self.urca_ok()
        for corp in ({'atasamente': [id_]}, {'atasamente': [id_], 'text': '   '}):
            r = self.client.post('/api/asistent/fir', json=corp, headers=self.h(DEVICE))
            self.assertEqual(r.status_code, 400)
            self.assertIn('corpul.text', r.get_json()['error'])

    def test_asistentul_trimite_atasamente_din_v1_13(self):
        id_ = self.urca_ok()
        self.assertEqual(self.scrie_asistent(atasamente=[id_]).status_code, 201)
        self.assertEqual(self.vedere()['fir'][0]['atasamente'], [id_])

    def test_cu_tokenul_de_masina_fara_cine_merge_la_fel(self):
        id_ = self.urca_ok()
        self.assertEqual(self.client.post('/api/asistent/fir', json={'text': 'x', 'atasamente': [id_]}, headers=self.h(FULL)).status_code, 201)
        self.assertEqual(self.noi()[0]['atasamente'], [id_])


def _zip(*membri):
    """Un ZIP in memorie cu membrii dati ((nume, continut), ...), ca cele Office din teste."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for nume, continut in membri:
            z.writestr(nume, continut)
    return buf.getvalue()


CT = ('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
CT_MACRO = ('[Content_Types].xml', '<Types><Override PartName="/xl/workbook.xml" ContentType="application/vnd.ms-excel.sheet.macroEnabled.main+xml"/></Types>')
XLSX = _zip(CT, ('xl/workbook.xml', '<workbook/>'), ('xl/worksheets/sheet1.xml', '<worksheet/>'))
DOCX = _zip(CT, ('word/document.xml', '<document/>'))
PPTX = _zip(CT, ('ppt/presentation.xml', '<presentation/>'))
GIF = b'GIF89a' + b'g' * 50
MD = '# Titlu\n\n- ăâîșț\n'.encode('utf-8')
CSV = 'a;b\n1;2\n'.encode('utf-8')
TXT = 'salut\nlume\n'.encode('utf-8')
TIP_XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
TIP_DOCX = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
TIP_PPTX = 'application/vnd.openxmlformats-officedocument.presentationml.presentation'
# (octeti, nume de fisier, tip declarat de client, tip servit, extensie pe disc, `Content-Disposition` implicit)
TIPURI_V113 = (
    (GIF, 'anim.gif', 'image/gif', 'image/gif', 'gif', 'inline'),
    (XLSX, 'Montaj.xlsx', TIP_XLSX, TIP_XLSX, 'xlsx', 'attachment'),
    (DOCX, 'Raport.docx', TIP_DOCX, TIP_DOCX, 'docx', 'attachment'),
    (PPTX, 'Prezentare.pptx', TIP_PPTX, TIP_PPTX, 'pptx', 'attachment'),
    (MD, 'note.md', 'text/markdown', 'text/markdown; charset=utf-8', 'md', 'inline'),
    (CSV, 'date.csv', 'text/csv', 'text/csv; charset=utf-8', 'csv', 'inline'),
    (TXT, 'jurnal.txt', 'text/plain', 'text/plain; charset=utf-8', 'txt', 'inline'),
)


class FisiereV113(Baza):
    """v1.13: tipurile noi (GIF, xlsx, docx, pptx, Markdown, CSV, text), numele pastrat si sidecar-ul `<id>.json`, descarcarea cu `Content-Disposition`,
    `GET .../atasamente/<id>/info`, `atasamente` pe mesajul asistentului, `fisiere` pe fiecare mesaj si capabilitatea `fisiere`."""

    def dir_at(self):
        return os.path.join(self.dir, 'atasamente')

    def tot_pe_disc(self):
        return sorted(os.listdir(self.dir_at())) if os.path.isdir(self.dir_at()) else []

    def urca(self, octeti, fisier='fisier.bin', declarat='application/octet-stream', token=DEVICE, **camp):
        """`fisier` = numele din multipart, `declarat` = tipul spus de client, `camp` = restul campurilor de formular (ex. `nume`)."""
        return self.client.post('/api/asistent/atasamente', headers=self.h(token), content_type='multipart/form-data',
                                data={'fisier': (io.BytesIO(octeti), fisier, declarat), **camp})

    def urca_ok(self, octeti, fisier='fisier.bin', declarat='application/octet-stream', **camp):
        r = self.urca(octeti, fisier, declarat, **camp)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()

    def descarca(self, id_, token=DEVICE, **query):
        r = self.client.get('/api/asistent/atasamente/%s' % id_, headers=self.h(token), query_string=query or None)
        r.get_data()
        r.close()
        return r

    def info(self, id_, token=DEVICE):
        return self.client.get('/api/asistent/atasamente/%s/info' % id_, headers=self.h(token))

    def sidecar(self, id_):
        with open(os.path.join(self.dir_at(), id_ + '.json'), 'rb') as fh:
            return json.loads(fh.read().decode('utf-8'))

    def scrie_vechi(self, id_='a_0123456789ab', octeti=PDF, ext='pdf'):
        """Un atasament din v1.7: doar fisierul de date, fara `.json`."""
        os.makedirs(self.dir_at(), exist_ok=True)
        with open(os.path.join(self.dir_at(), '%s.%s' % (id_, ext)), 'wb') as fh:
            fh.write(octeti)
        return id_

    # ----- tipurile

    def test_fiecare_tip_nou_se_accepta_cu_tipul_si_extensia_lui(self):
        for octeti, fisier, declarat, servit, ext, _ in TIPURI_V113:
            with self.subTest(ext=ext):
                corp = self.urca_ok(octeti, fisier, declarat)
                self.assertEqual(sorted(corp), ['id', 'marime', 'nume', 'sha256', 'tip'])
                self.assertEqual((corp['tip'], corp['marime'], corp['nume']), (servit, len(octeti), fisier))
                self.assertEqual(corp['sha256'], hashlib.sha256(octeti).hexdigest())
                with open(os.path.join(self.dir_at(), '%s.%s' % (corp['id'], ext)), 'rb') as fh:
                    self.assertEqual(fh.read(), octeti)
        self.assertEqual([n for n in self.tot_pe_disc() if n.endswith('.tmp')], [])

    def test_tipul_vine_din_octeti_oricare_ar_fi_tipul_declarat(self):
        for octeti, fisier, ext in ((XLSX, 'x.xlsx', 'xlsx'), (DOCX, 'x.docx', 'docx'), (PPTX, 'x.pptx', 'pptx')):
            for declarat in ('application/zip', 'application/x-zip-compressed', 'application/octet-stream', ''):
                with self.subTest(ext=ext, declarat=declarat):
                    self.assertEqual(self.urca_ok(octeti, fisier, declarat)['nume'], fisier)
        # Windows declara un .csv drept `application/vnd.ms-excel`
        self.assertEqual(self.urca_ok(CSV, 'date.csv', 'application/vnd.ms-excel')['tip'], 'text/csv; charset=utf-8')
        self.assertEqual(self.urca_ok(MD, 'n.md', 'text/x-markdown')['tip'], 'text/markdown; charset=utf-8')
        self.assertEqual(self.urca_ok(TXT, 'n.txt', 'text/plain')['tip'], 'text/plain; charset=utf-8')

    def test_tipuri_declarate_in_afara_listei_dau_415_si_pentru_octeti_buni(self):
        for declarat in ('text/html', 'image/svg+xml', 'application/xhtml+xml', 'application/javascript', 'application/x-msdownload', 'video/quicktime',
                         'application/msword', 'application/vnd.ms-excel.sheet.macroEnabled.12', 'application/json'):
            with self.subTest(declarat=declarat):
                self.assertEqual(self.urca(TXT, 'n.txt', declarat).status_code, 415)
                self.assertEqual(self.urca(XLSX, 'n.xlsx', declarat).status_code, 415)
        self.assertEqual(self.tot_pe_disc(), [])

    def test_textul_se_alege_dupa_nume_nu_dupa_continut(self):
        cazuri = (('a.md', 'md'), ('A.MD', 'md'), ('a.markdown', 'md'), ('a.csv', 'csv'), ('A.CSV', 'csv'), ('a.txt', 'txt'), ('a.log', 'txt'),
                  ('a.json', 'txt'), ('fara-extensie', 'txt'), ('', 'txt'))
        for fisier, ext in cazuri:
            with self.subTest(fisier=fisier):
                self.assertEqual(self.urca_ok(TXT, fisier, 'text/plain')['nume'].rpartition('.')[2], ext)

    def test_bom_utf8_se_accepta_la_texte(self):
        for fisier, ext in (('n.md', 'md'), ('n.csv', 'csv'), ('n.txt', 'txt')):
            with self.subTest(ext=ext):
                corp = self.urca_ok(b'\xef\xbb\xbf' + MD, fisier, 'text/plain')
                self.assertEqual(self.descarca(corp['id']).get_data(), b'\xef\xbb\xbf' + MD, 'textele nu se re-codeaza')

    def test_zip_care_nu_e_office_sau_are_macro_da_415(self):
        cazuri = (('zip oarecare', _zip(('a.txt', 'x'))),
                  ('fara [Content_Types].xml', _zip(('xl/workbook.xml', '<w/>'))),
                  ('fara membrul principal', _zip(CT, ('xl/styles.xml', '<s/>'))),
                  ('xlsm (tip de continut cu macro)', _zip(CT_MACRO, ('xl/workbook.xml', '<w/>'))),
                  ('xlsm (vbaProject.bin)', _zip(CT, ('xl/workbook.xml', '<w/>'), ('xl/vbaProject.bin', b'\x01'))),
                  ('docm', _zip(CT, ('word/document.xml', '<d/>'), ('word/vbaProject.bin', b'\x01'))),
                  ('pptm', _zip(CT, ('ppt/presentation.xml', '<p/>'), ('ppt/vbaProject.bin', b'\x01'))),
                  ('xlsx trunchiat', XLSX[:len(XLSX) // 2]),
                  ('doar antetul ZIP', b'PK\x03\x04' + b'\x00' * 40),
                  ('xlsb (fara workbook.xml)', _zip(CT, ('xl/workbook.bin', b'\x01'))))
        for nume, octeti in cazuri:
            for declarat in ('application/zip', TIP_XLSX):
                with self.subTest(nume, declarat=declarat):
                    r = self.urca(octeti, 'x.xlsx', declarat)
                    self.assertEqual(r.status_code, 415, r.get_data(as_text=True))
        self.assertEqual(self.tot_pe_disc(), [], 'respinsul nu lasa nici fisier, nici .json')

    def test_formatele_vechi_si_executabilele_dau_415(self):
        ole = b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1' + b'\x00' * 100                       # .xls, .doc, .ppt vechi
        cazuri = (('xls', ole, 'a.xls'), ('doc', ole, 'a.doc'), ('exe', b'MZ\x90\x00\x03' + b'\x00' * 60, 'a.exe'),
                  ('elf', b'\x7fELF\x02\x01\x01' + b'\x00' * 60, 'a.bin'), ('gzip', b'\x1f\x8b\x08\x00' + b'\x00' * 20, 'a.gz'))
        for nume, octeti, fisier in cazuri:
            with self.subTest(nume):
                self.assertEqual(self.urca(octeti, fisier).status_code, 415)
        self.assertEqual(self.tot_pe_disc(), [])

    def test_utf8_invalid_sau_nul_dau_415(self):
        cazuri = (('latin-1', 'tăiere'.encode('iso-8859-2')), ('octet izolat', b'abc\xff'), ('NUL', b'abc\x00def'),
                  ('UTF-16', 'salut'.encode('utf-16')), ('UTF-16 fara BOM', 'salut'.encode('utf-16-le')), ('doar NUL', b'\x00'))
        for nume, octeti in cazuri:
            for fisier in ('a.txt', 'a.md', 'a.csv'):
                with self.subTest(nume, fisier=fisier):
                    self.assertEqual(self.urca(octeti, fisier, 'text/plain').status_code, 415)
        self.assertEqual(self.tot_pe_disc(), [])

    def test_html_svg_si_executabile_nu_intra_nici_ca_text(self):
        html = b'<!DOCTYPE html><html><body><script>alert(1)</script></body></html>'
        svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
        cazuri = (('html in .txt', html, 'a.txt'), ('html in .md', b'  \n<html>x</html>', 'a.md'), ('svg in .txt', svg, 'a.txt'),
                  ('svg cu antet xml', b'<?xml version="1.0"?>\n<svg xmlns="http://www.w3.org/2000/svg"/>', 'a.txt'),
                  ('BOM + html', b'\xef\xbb\xbf<HTML>', 'a.txt'), ('text in .html', TXT, 'pagina.html'), ('text in .HTM', TXT, 'pagina.HTM'),
                  ('text in .svg', TXT, 'a.svg'), ('text in .exe', TXT, 'a.exe'), ('text in .bat', TXT, 'a.bat'), ('text in .ps1', TXT, 'a.ps1'))
        for nume, octeti, fisier in cazuri:
            for declarat in ('text/plain', 'application/octet-stream'):
                with self.subTest(nume, declarat=declarat):
                    self.assertEqual(self.urca(octeti, fisier, declarat).status_code, 415)
        self.assertEqual(self.tot_pe_disc(), [])
        self.assertEqual(self.urca(b'# Cum se foloseste <html> in md\n', 'a.md', 'text/plain').status_code, 201, 'un marcaj in mijlocul textului nu face HTML din el')

    def test_marimea_si_limita_pe_ora_raman_ca_in_v1_7(self):
        self.assertEqual(self.urca(b'a' * (10 * 1024 * 1024 + 1), 'mare.txt', 'text/plain').status_code, 413)
        self.assertEqual(self.urca(b'', 'gol.txt', 'text/plain').status_code, 400)
        self.assertEqual(self.urca(b'a' * (10 * 1024 * 1024), 'maxim.txt', 'text/plain').status_code, 201)
        for _ in range(19):
            self.urca_ok(TXT, 'a.txt', 'text/plain')
        r = self.urca(TXT, 'a.txt', 'text/plain')
        self.assertEqual(r.status_code, 429, r.get_data(as_text=True))
        self.assertIn('Retry-After', r.headers)

    def test_numaratoarea_pe_ora_nu_numara_json_urile(self):
        for _ in range(7):
            self.urca_ok(TXT, 'a.txt', 'text/plain')
        self.assertEqual(len(self.tot_pe_disc()), 14)
        self.assertEqual(len(asistent._momente_atasamente(self.acum)), 7)
        # si limita se atinge la 20 de fisiere, nu la 10 (20 de fisiere + 20 de `.json` = 40 de intrari pe disc)
        for _ in range(13):
            self.urca_ok(TXT, 'a.txt', 'text/plain')
        self.assertEqual((len(self.tot_pe_disc()), len(asistent._momente_atasamente(self.acum))), (40, 20))
        self.assertEqual(self.urca(TXT, 'a.txt', 'text/plain').status_code, 429)

    def test_tokenurile_ca_in_v1_7(self):
        self.assertEqual(self.urca(TXT, 'a.txt', token=None).status_code, 401)
        self.assertEqual(self.urca(TXT, 'a.txt', token='gresit').status_code, 401)
        self.assertEqual(self.tot_pe_disc(), [])
        for token in (DEVICE, FULL):
            self.assertEqual(self.urca(XLSX, 'a.xlsx', token=token).status_code, 201)
        id_ = self.urca_ok(XLSX, 'a.xlsx')['id']
        for ruta in ('/api/asistent/atasamente/%s', '/api/asistent/atasamente/%s/info'):
            self.assertEqual(self.client.get(ruta % id_).status_code, 401)
            self.assertEqual(self.client.get(ruta % id_, headers=self.h('gresit')).status_code, 401)

    # ----- numele

    def test_numele_se_curata(self):
        lung = 'a' * 200 + '.xlsx'
        cazuri = (('cale unix', '../../etc/Montaj.xlsx', 'Montaj.xlsx'),
                  ('cale windows', 'C:\\Users\\ion\\Montaj.xlsx', 'Montaj.xlsx'),
                  ('cale mixta', 'a/b\\c/Montaj.xlsx', 'Montaj.xlsx'),
                  ('caractere interzise', 'a:b*c?d"e<f>g|h.xlsx', 'abcdefgh.xlsx'),
                  ('control si directie', 'a\x01b\x1f\x7fc\u202ed\u200ee\x85f.xlsx', 'abcdef.xlsx'),
                  ('spatii la capete', '   Montaj lunar  .xlsx  ', 'Montaj lunar.xlsx'),
                  ('spatii in mijloc raman', 'Montaj  lunar.xlsx', 'Montaj  lunar.xlsx'),
                  ('extensie cu majuscule', 'Montaj.XLSX', 'Montaj.xlsx'),
                  ('alta extensie decat tipul', 'Montaj.xls', 'Montaj.xlsx'),
                  ('fara extensie', 'Montaj', 'Montaj.xlsx'),
                  ('punct la sfarsit', 'Montaj.', 'Montaj.xlsx'),
                  ('mai multe puncte', 'Montaj v1.2.final.xlsx', 'Montaj v1.2.final.xlsx'),
                  ('versiune fara extensie', 'Plan 1.5', 'Plan 1.5.xlsx'),
                  ('versiune cu v fara extensie', 'Oferta v1.2', 'Oferta v1.2.xlsx'),
                  ('sufix necunoscut ramane', 'Raport.final', 'Raport.final.xlsx'),
                  ('versiune si extensie', 'Plan 1.5.xlsx', 'Plan 1.5.xlsx'),
                  ('diacritice', 'Raport lună ț.xlsx', 'Raport lună ț.xlsx'),
                  ('120 de caractere cu tot cu extensie', lung, 'a' * 115 + '.xlsx'))
        for nume, brut, asteptat in cazuri:
            with self.subTest(nume):
                corp = self.urca_ok(XLSX, 'x.xlsx', TIP_XLSX, nume=brut)
                self.assertEqual(corp['nume'], asteptat)
                self.assertEqual(self.sidecar(corp['id'])['nume'], asteptat)
        self.assertEqual(len(asistent._nume_final('a' * 500, 'xlsx', 'a_000000000000')), 120)

    def test_extensia_se_pune_dupa_tipul_din_octeti(self):
        self.assertEqual(self.urca_ok(JPEG, 'poza.png', 'image/png')['nume'], 'poza.jpg')
        self.assertEqual(self.urca_ok(PNG, 'poza.jpeg', 'image/jpeg')['nume'], 'poza.png')
        self.assertEqual(self.urca_ok(PDF, 'raport.docx', 'application/pdf')['nume'], 'raport.pdf')
        self.assertEqual(self.urca_ok(XLSX, 'tabel.csv', 'text/csv')['nume'], 'tabel.xlsx')

    def test_gol_dupa_curatare_da_id_punct_extensie(self):
        for brut in ('...', '///', '???', '.xlsx', '  ', '\x01\x02'):
            with self.subTest(brut=repr(brut)):
                corp = self.urca_ok(XLSX, 'x.xlsx', TIP_XLSX, nume=brut) if brut.strip() else self.urca_ok(XLSX, '', TIP_XLSX, nume=brut)
                self.assertEqual(corp['nume'], corp['id'] + '.xlsx')

    def test_campul_nume_are_intaietate_si_numele_din_multipart_e_rezerva(self):
        self.assertEqual(self.urca_ok(XLSX, 'blob', TIP_XLSX, nume='Plan.xlsx')['nume'], 'Plan.xlsx')
        self.assertEqual(self.urca_ok(XLSX, 'Din multipart.xlsx', TIP_XLSX)['nume'], 'Din multipart.xlsx')
        self.assertEqual(self.urca_ok(XLSX, 'Din multipart.xlsx', TIP_XLSX, nume='')['nume'], 'Din multipart.xlsx', 'nume gol = lipsa')
        self.assertEqual(self.urca_ok(XLSX, 'Din multipart.xlsx', TIP_XLSX, nume='   ')['nume'], 'Din multipart.xlsx')

    def test_sidecar_cu_numele_tipul_marimea_sha_si_momentul(self):
        corp = self.urca_ok(XLSX, 'Montaj.xlsx', TIP_XLSX)
        meta = self.sidecar(corp['id'])
        self.assertEqual(meta, {'nume': 'Montaj.xlsx', 'tip': TIP_XLSX, 'marime': len(XLSX), 'sha256': hashlib.sha256(XLSX).hexdigest(),
                                'ts': '2026-11-22T08:00:00Z'})
        self.assertEqual(sorted(self.tot_pe_disc()), sorted([corp['id'] + '.json', corp['id'] + '.xlsx']))
        if os.name == 'posix':
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.dir_at(), corp['id'] + '.json')).st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.dir_at(), corp['id'] + '.xlsx')).st_mode), 0o600)

    def test_sidecar_scris_inaintea_fisierului_si_scos_daca_fisierul_pica(self):
        scrise = []
        real = asistent._scrie_atomic

        def pica_la_al_doilea(nume, octeti, moment=None):
            scrise.append(nume)
            if len(scrise) == 2:
                raise OSError('disc plin')
            return real(nume, octeti, moment)
        with mock.patch.object(asistent, '_scrie_atomic', side_effect=pica_la_al_doilea):
            self.assertEqual(self.urca(XLSX, 'a.xlsx', TIP_XLSX).status_code, 500)
        self.assertTrue(scrise[0].endswith('.json') and scrise[1].endswith('.xlsx'), scrise)
        self.assertEqual(self.tot_pe_disc(), [], 'nici fisier, nici .json ramas')

    def test_sidecar_fara_fisier_de_date_nu_e_un_atasament(self):
        corp = self.urca_ok(XLSX, 'a.xlsx', TIP_XLSX)
        os.remove(os.path.join(self.dir_at(), corp['id'] + '.xlsx'))
        self.assertEqual(self.descarca(corp['id']).status_code, 404)
        self.assertEqual(self.info(corp['id']).status_code, 404)
        r = self.scrie_ion('Vezi', atasamente=[corp['id']])
        self.assertEqual((r.status_code, r.get_json()['error']), (400, 'corpul.atasamente[0]: atasament necunoscut'))
        self.assertEqual(len(asistent._momente_atasamente(self.acum)), 0)

    # ----- descarcarea

    def test_octetii_sunt_cei_urcati_cu_tipul_si_antetele_fiecarui_tip(self):
        for octeti, fisier, declarat, servit, ext, mod in TIPURI_V113:
            with self.subTest(ext=ext):
                corp = self.urca_ok(octeti, fisier, declarat)
                r = self.descarca(corp['id'])
                self.assertEqual(r.status_code, 200)
                self.assertEqual(r.get_data(), octeti)
                self.assertEqual(hashlib.sha256(r.get_data()).hexdigest(), corp['sha256'])
                self.assertEqual(r.content_type, servit)
                self.assertEqual(r.headers['Content-Disposition'], "%s; filename*=UTF-8''%s" % (mod, fisier))
                self.assertEqual(r.headers['X-Content-Type-Options'], 'nosniff')
                self.assertEqual(r.headers['Cache-Control'], 'private, max-age=86400')

    def test_descarca_1_forteaza_attachment_pentru_orice_tip(self):
        for octeti, fisier, declarat, _, ext, _ in TIPURI_V113 + ((JPEG, 'poza.jpg', 'image/jpeg', 'image/jpeg', 'jpg', 'inline'),
                                                                   (PDF, 'act.pdf', 'application/pdf', 'application/pdf', 'pdf', 'inline')):
            with self.subTest(ext=ext):
                id_ = self.urca_ok(octeti, fisier, declarat)['id']
                r = self.descarca(id_, descarca='1')
                self.assertEqual(r.headers['Content-Disposition'], "attachment; filename*=UTF-8''%s" % fisier)
                self.assertEqual(r.get_data(), octeti)
        id_ = self.urca_ok(JPEG, 'poza.jpg', 'image/jpeg')['id']
        for valoare in ('0', '', 'true', 'da'):
            self.assertTrue(self.descarca(id_, descarca=valoare).headers['Content-Disposition'].startswith('inline;'), valoare)

    def test_numele_cu_diacritice_si_spatii_se_url_codeaza_in_antet(self):
        id_ = self.urca_ok(XLSX, 'x.xlsx', TIP_XLSX, nume='Raport lună ț (v1).xlsx')['id']
        antet = self.descarca(id_).headers['Content-Disposition']
        self.assertEqual(antet, "attachment; filename*=UTF-8''Raport%20lun%C4%83%20%C8%9B%20%28v1%29.xlsx")
        antet.encode('ascii')

    def test_un_nume_nu_poate_injecta_antete(self):
        id_ = self.urca_ok(XLSX, 'x.xlsx', TIP_XLSX, nume='a\r\nSet-Cookie: x=1\r\n.xlsx')['id']
        r = self.descarca(id_)
        self.assertEqual(r.headers['Content-Disposition'], "attachment; filename*=UTF-8''aSet-Cookie%20x%3D1.xlsx")
        self.assertNotIn('x=1', ' '.join(r.headers.getlist('Set-Cookie')), 'numele nu a ajuns intr-un antet propriu')

    def test_range_si_conditional_merg_si_pe_tipurile_noi(self):
        id_ = self.urca_ok(XLSX, 'a.xlsx', TIP_XLSX)['id']
        r = self.client.get('/api/asistent/atasamente/%s' % id_, headers=dict(self.h(DEVICE), Range='bytes=0-3'))
        self.assertEqual((r.status_code, r.get_data()), (206, b'PK\x03\x04'))
        r.close()
        etag = self.descarca(id_).headers['ETag']
        r = self.client.get('/api/asistent/atasamente/%s' % id_, headers=dict(self.h(DEVICE), **{'If-None-Match': etag}))
        self.assertEqual(r.status_code, 304)
        r.close()

    def test_atasamentul_vechi_fara_json_are_numele_id_punct_extensie(self):
        id_ = self.scrie_vechi()
        r = self.descarca(id_)
        self.assertEqual((r.status_code, r.get_data(), r.content_type), (200, PDF, 'application/pdf'))
        self.assertEqual(r.headers['Content-Disposition'], "inline; filename*=UTF-8''a_0123456789ab.pdf")

    # ----- /info

    def test_info_da_numele_tipul_marimea_si_sha256(self):
        corp = self.urca_ok(XLSX, 'Montaj.xlsx', TIP_XLSX)
        for token in (DEVICE, FULL):
            r = self.info(corp['id'], token)
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            self.assertEqual(r.get_json(), {'id': corp['id'], 'nume': 'Montaj.xlsx', 'tip': TIP_XLSX, 'marime': len(XLSX),
                                            'sha256': hashlib.sha256(XLSX).hexdigest()})
        self.login()
        r = self.client.get('/api/asistent/atasamente/%s/info' % corp['id'])
        self.assertEqual(r.status_code, 200)

    def test_info_la_atasament_vechi_calculeaza_sha256_la_cerere(self):
        id_ = self.scrie_vechi()
        r = self.info(id_)
        self.assertEqual(r.get_json(), {'id': id_, 'nume': id_ + '.pdf', 'tip': 'application/pdf', 'marime': len(PDF),
                                        'sha256': hashlib.sha256(PDF).hexdigest()})
        self.assertEqual(self.tot_pe_disc(), [id_ + '.pdf'], 'calculul nu scrie nimic pe disc')

    def test_info_cu_json_stricat_cade_pe_valorile_implicite(self):
        corp = self.urca_ok(XLSX, 'Montaj.xlsx', TIP_XLSX)
        cale = os.path.join(self.dir_at(), corp['id'] + '.json')
        for continut in (b'nu e json', b'[1, 2]', b'\xff\xfe', b'{"nume": 5, "sha256": "x"}', b''):
            with self.subTest(continut=continut):
                with open(cale, 'wb') as fh:
                    fh.write(continut)
                r = self.info(corp['id'])
                self.assertEqual(r.status_code, 200)
                self.assertEqual(r.get_json(), {'id': corp['id'], 'nume': corp['id'] + '.xlsx', 'tip': TIP_XLSX, 'marime': len(XLSX),
                                                'sha256': hashlib.sha256(XLSX).hexdigest()})

    def test_info_necunoscut_sau_cu_id_gresit_da_404(self):
        self.urca_ok(XLSX, 'a.xlsx', TIP_XLSX)
        for id_ in ('a_ffffffffffff', '..', 'a_abc', 'a_ffffffffffff.xlsx', '%2e%2e', 'm_abcdef', 'a_' + 'F' * 12):
            with self.subTest(id=id_):
                self.assertEqual(self.info(id_).status_code, 404)

    # ----- mesajele

    def test_mesajul_asistentului_poarta_atasamente(self):
        a, b = self.urca_ok(XLSX, 'Montaj.xlsx', TIP_XLSX)['id'], self.urca_ok(JPEG, 'poza.jpg', 'image/jpeg')['id']
        r = self.scrie_asistent(tip='raspuns', text='Ti-am pregatit tabelul.', atasamente=[a, b])
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        m = self.vedere()['fir'][-1]
        self.assertEqual((m['cine'], m['atasamente']), ('asistent', [a, b]))
        self.assertEqual(self.randuri('fir.jsonl')[-1]['atasamente'], [a, b])

    def test_mesajul_asistentului_fara_atasamente_isi_pastreaza_randul(self):
        self.assertEqual(self.scrie_asistent().status_code, 201)
        self.assertNotIn('atasamente', self.randuri('fir.jsonl')[0])
        m = self.vedere()['fir'][0]
        self.assertEqual((m['atasamente'], m['fisiere']), ([], []))
        self.assertEqual(self.scrie_asistent(atasamente=None).status_code, 201)

    def test_mesajul_asistentului_cu_atasamente_gresite_da_400_cu_calea_si_nu_scrie(self):
        bun = self.urca_ok(XLSX, 'a.xlsx', TIP_XLSX)['id']
        ids = [self.urca_ok(TXT, 'a.txt', 'text/plain')['id'] for _ in range(4)]
        cazuri = (('inexistent', [bun, 'a_ffffffffffff'], 'corpul.atasamente[1]: atasament necunoscut'),
                  ('format gresit', ['a_xyz'], 'corpul.atasamente[0]'), ('traversal', ['../fir'], 'corpul.atasamente[0]'),
                  ('numar', [5], 'corpul.atasamente[0]'), ('duplicat', [bun, bun], 'corpul.atasamente[1]: duplicat'),
                  ('nu e lista', bun, 'corpul.atasamente'), ('lista goala', [], 'corpul.atasamente: minimum 1 atasament'),
                  ('cinci', [bun] + ids, 'corpul.atasamente'))
        for nume, valoare, asteptat in cazuri:
            with self.subTest(nume):
                r = self.scrie_asistent(atasamente=valoare)
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn(asteptat, r.get_json()['error'])
        self.assertEqual(self.randuri('fir.jsonl'), [], 'niciun mesaj scris')
        self.assertEqual(self.scrie_asistent(atasamente=[bun] + ids[:3]).status_code, 201, 'patru la limita')

    def test_mesajul_asistentului_cu_atasamente_cere_tot_tokenul_de_masina(self):
        id_ = self.urca_ok(XLSX, 'a.xlsx', TIP_XLSX)['id']
        self.assertEqual(self.scrie_asistent(token=DEVICE, atasamente=[id_]).status_code, 403)
        self.assertEqual(self.scrie_asistent(token=None, atasamente=[id_]).status_code, 401)
        self.login()
        csrf = {'X-CSRF-Token': self.client.get_cookie('csrf_token').value}
        r = self.client.post('/api/asistent/fir', headers=csrf, json={'cine': 'asistent', 'tip': 'info', 'text': 'x', 'atasamente': [id_]})
        self.assertEqual(r.status_code, 403, 'sesiunea scrie ca Ion; `cine: asistent` ramane doar al tokenului de masina')

    def test_mesajul_lui_ion_ramane_neschimbat_si_primeste_tipurile_noi(self):
        a, b = self.urca_ok(DOCX, 'Raport.docx', TIP_DOCX)['id'], self.urca_ok(CSV, 'date.csv', 'text/csv')['id']
        self.assertEqual(self.scrie_ion('Uita-te la ele', atasamente=[a, b]).status_code, 201)
        self.assertEqual(self.noi()[0]['atasamente'], [a, b])
        r = self.scrie_ion('x', atasamente=[a, 'a_ffffffffffff'])
        self.assertEqual((r.status_code, r.get_json()['error']), (400, 'corpul.atasamente[1]: atasament necunoscut'))

    def test_fisiere_pe_fiecare_mesaj_in_ordinea_din_atasamente(self):
        a = self.urca_ok(XLSX, 'Montaj.xlsx', TIP_XLSX)
        b = self.urca_ok(JPEG, 'poza.jpg', 'image/jpeg')
        c = self.urca_ok(MD, 'note.md', 'text/markdown')
        self.assertEqual(self.scrie_ion('Fisiere', atasamente=[c['id'], a['id'], b['id']]).status_code, 201)
        asteptat = [{'id': c['id'], 'nume': 'note.md', 'tip': 'text/markdown; charset=utf-8', 'marime': len(MD)},
                    {'id': a['id'], 'nume': 'Montaj.xlsx', 'tip': TIP_XLSX, 'marime': len(XLSX)},
                    {'id': b['id'], 'nume': 'poza.jpg', 'tip': 'image/jpeg', 'marime': len(JPEG)}]
        m = self.vedere()['fir'][0]
        self.assertEqual(m['fisiere'], asteptat)
        self.assertEqual(m['atasamente'], [c['id'], a['id'], b['id']], '`atasamente` ramane lista de id-uri, ca in v1.7')
        self.assertEqual(self.noi()[0]['fisiere'], asteptat)
        self.assertEqual(self.vedere(FULL)['fir'][0]['fisiere'], asteptat)
        # `?dupa=`: acelasi mesaj, aceeasi forma
        rev = self.vedere()['fir_rev']
        self.assertEqual(self.scrie_ion('Altul').status_code, 201)
        r = self.client.get('/api/asistent', headers=self.h(DEVICE), query_string={'dupa': rev})
        self.assertEqual([x['fisiere'] for x in r.get_json()['fir']], [[]])

    def test_fisiere_la_mesajul_asistentului(self):
        a = self.urca_ok(PPTX, 'Prezentare.pptx', TIP_PPTX)
        self.assertEqual(self.scrie_asistent(tip='raspuns', atasamente=[a['id']]).status_code, 201)
        m = self.vedere()['fir'][0]
        self.assertEqual(m['fisiere'], [{'id': a['id'], 'nume': 'Prezentare.pptx', 'tip': TIP_PPTX, 'marime': len(PPTX)}])

    def test_fisiere_sare_peste_id_urile_fara_fisier_pe_disc(self):
        bun = self.urca_ok(XLSX, 'a.xlsx', TIP_XLSX)['id']
        self.scrie_randuri('fir.jsonl', [{'id': 'm_000001', 'ts': '2026-11-22T08:00:00Z', 'cine': 'ion', 'tip': 'mesaj', 'text': 'x', 'stare': 'nou',
                                          'atasamente': ['a_ffffffffffff', bun, 'a_000000000000', 5, None, '../fir']}])
        self.assertEqual([f['id'] for f in self.vedere()['fir'][0]['fisiere']], [bun])
        self.scrie_randuri('fir.jsonl', [{'id': 'm_000001', 'ts': '2026-11-22T08:00:00Z', 'cine': 'ion', 'tip': 'mesaj', 'text': 'x', 'stare': 'nou',
                                          'atasamente': 'nu-e-lista'}])
        m = self.vedere()['fir'][0]
        self.assertEqual((m['atasamente'], m['fisiere']), ([], []))

    def test_fisiere_la_mesajul_cu_atasament_vechi_fara_json(self):
        vechi = self.scrie_vechi()
        nou = self.urca_ok(XLSX, 'Montaj.xlsx', TIP_XLSX)['id']
        self.scrie_randuri('fir.jsonl', [{'id': 'm_000001', 'ts': '2026-11-22T08:00:00Z', 'cine': 'ion', 'tip': 'mesaj', 'text': 'x', 'stare': 'nou',
                                          'atasamente': [vechi, nou]}])
        self.assertEqual(self.vedere()['fir'][0]['fisiere'],
                         [{'id': vechi, 'nume': vechi + '.pdf', 'tip': 'application/pdf', 'marime': len(PDF)},
                          {'id': nou, 'nume': 'Montaj.xlsx', 'tip': TIP_XLSX, 'marime': len(XLSX)}])

    def test_fisierele_unui_mesaj_scos_din_fisier_dispar_din_fisiere_dar_nu_strica_get(self):
        id_ = self.urca_ok(XLSX, 'a.xlsx', TIP_XLSX)['id']
        self.scrie_ion('x', atasamente=[id_])
        os.remove(os.path.join(self.dir_at(), id_ + '.xlsx'))
        m = self.vedere()['fir'][0]
        self.assertEqual((m['atasamente'], m['fisiere']), ([id_], []))

    def test_cadrul_inghetat_ramane_atasament_fara_json(self):
        # cadrele inghetate scrise in v1.12-v1.17 (scoase in v1.18) sunt `a_<id>.jpg` fara `.json`: fisierul se gaseste si se serveste, cu numele implicit
        id_ = 'a_' + 'c' * 12
        self.scrie_vechi(id_, JPEG, 'jpg')
        r = self.descarca(id_)
        self.assertEqual((r.status_code, r.content_type, r.get_data()), (200, 'image/jpeg', JPEG))
        self.assertEqual(self.info(id_).get_json()['nume'], id_ + '.jpg')

    # ----- capabilitatea

    def test_capabilitatea_fisiere(self):
        for token in (DEVICE, FULL):
            caps = self.vedere(token)['capabilitati']
            self.assertIn('fisiere', caps)
            self.assertIn('atasamente', caps)
        self.assertIn('fisiere', asistent.CAPABILITATI)


# v1.19: antetele reale ale containerelor (primii octeti scosi de ffmpeg 7 din fisiere adevarate), plus umplutura
WAV = b'RIFF\xc6\xc6\x13\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00\xc0\x5d\x00\x00\x80\xbb\x00\x00\x02\x00\x10\x00data' + b'\x00' * 200
MP3_ID3 = b'ID3\x04\x00\x00\x00\x00\x00\x22TSSE' + b'\x00' * 200
MP3_CADRU = b'\xff\xfb\x50\xc4' + b'\x00' * 200                     # MPEG-1 Layer III, 64 kb/s, 44,1 kHz, fara ID3
OGG = b'OggS\x00\x02' + b'\x00' * 200
M4A = b'\x00\x00\x00\x1cftypM4A \x00\x00\x02\x00' + b'\x00' * 200
MP4 = b'\x00\x00\x00\x20ftypisom\x00\x00\x02\x00isomiso2avc1mp41' + b'\x00' * 200
WEBM = b'\x1a\x45\xdf\xa3\x9f\x42\x86\x81\x01\x42\xf7\x81\x01\x42\xf2\x81\x04\x42\xf3\x81\x08\x42\x82\x84webm\x42\x87\x81\x04' + b'\x00' * 200
TIPURI_V119 = (
    (WAV, 'Proba_TTS.wav', 'audio/wav', 'audio/wav', 'wav'),
    (MP3_ID3, 'nota.mp3', 'audio/mpeg', 'audio/mpeg', 'mp3'),
    (MP3_CADRU, 'fara-id3.mp3', 'audio/mpeg', 'audio/mpeg', 'mp3'),
    (OGG, 'nota.ogg', 'audio/ogg', 'audio/ogg', 'ogg'),
    (M4A, 'nota.m4a', 'audio/mp4', 'audio/mp4', 'm4a'),
    (MP4, 'Montaj.mp4', 'video/mp4', 'video/mp4', 'mp4'),
    (WEBM, 'clip.webm', 'video/webm', 'video/webm', 'webm'),
)


class MediaV119(Baza):
    """v1.19: audio (wav, mp3, ogg, m4a) si video (mp4, webm) in fir: tipul dupa octeti, servit `inline` cu Range, `fisiere` pe mesajul asistentului;
    QuickTime, Matroska, HEIF, AAC brut si un text care incepe cu „ID3” nu trec drept audio/video."""

    def dir_at(self):
        return os.path.join(self.dir, 'atasamente')

    def tot_pe_disc(self):
        return sorted(os.listdir(self.dir_at())) if os.path.isdir(self.dir_at()) else []

    def urca(self, octeti, fisier='fisier.bin', declarat='application/octet-stream', token=DEVICE, **camp):
        return self.client.post('/api/asistent/atasamente', headers=self.h(token), content_type='multipart/form-data',
                                data={'fisier': (io.BytesIO(octeti), fisier, declarat), **camp})

    def urca_ok(self, octeti, fisier='fisier.bin', declarat='application/octet-stream', **camp):
        r = self.urca(octeti, fisier, declarat, **camp)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()

    def descarca(self, id_, **antete):
        r = self.client.get('/api/asistent/atasamente/%s' % id_, headers=dict(self.h(DEVICE), **antete))
        r.get_data()
        r.close()
        return r

    def test_fiecare_tip_media_se_accepta_cu_tipul_si_extensia_lui(self):
        for octeti, fisier, declarat, servit, ext in TIPURI_V119:
            with self.subTest(fisier=fisier):
                corp = self.urca_ok(octeti, fisier, declarat)
                self.assertEqual((corp['tip'], corp['marime'], corp['nume']), (servit, len(octeti), fisier))
                with open(os.path.join(self.dir_at(), '%s.%s' % (corp['id'], ext)), 'rb') as fh:
                    self.assertEqual(fh.read(), octeti)

    def test_tipul_vine_din_octeti_si_numele_declarate_uzuale_trec(self):
        cazuri = ((WAV, 'audio/x-wav'), (WAV, 'audio/wave'), (WAV, 'audio/vnd.wave'), (WAV, ''), (WAV, 'application/octet-stream'),
                  (MP3_ID3, 'audio/mp3'), (OGG, 'application/ogg'), (M4A, 'audio/x-m4a'), (M4A, 'audio/m4a'), (WEBM, 'audio/webm'))
        for octeti, declarat in cazuri:
            with self.subTest(declarat=declarat):
                self.assertEqual(self.urca(octeti, 'x', declarat).status_code, 201)
        # un fisier redenumit: tipul si extensia vin din octeti, nu din nume
        self.assertEqual(self.urca_ok(WAV, 'gresit.mp3', 'audio/mpeg')['nume'], 'gresit.wav')

    def test_mp4_doar_cu_sunet_e_audio_cand_numele_spune_m4a(self):
        self.assertEqual(self.urca_ok(MP4, 'voce.m4a', 'audio/mp4')['tip'], 'audio/mp4')
        self.assertEqual(self.urca_ok(MP4, 'clip.mp4', 'video/mp4')['tip'], 'video/mp4')

    def test_containerele_nepermise_dau_415(self):
        cazuri = (('quicktime', b'\x00\x00\x00\x14ftypqt  \x00\x00\x00\x00qt  ' + b'\x00' * 100, 'a.mov'),
                  ('heic', b'\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic' + b'\x00' * 100, 'a.heic'),
                  ('avif', b'\x00\x00\x00\x1cftypavif\x00\x00\x00\x00avifmif1miaf' + b'\x00' * 100, 'a.avif'),
                  ('matroska', WEBM.replace(b'\x84webm', b'\x88matroska'), 'a.mkv'),
                  ('aac brut (ADTS)', b'\xff\xf1\x50\x80' + b'\x00' * 100, 'a.aac'),
                  ('mpeg layer I', b'\xff\xff\x50\xc4' + b'\x00' * 100, 'a.mp1'),
                  ('cadru mpeg cu rata rezervata', b'\xff\xfb\xf0\xc4' + b'\x00' * 100, 'a.mp3'),
                  ('avi', b'RIFF\x00\x00\x00\x00AVI LIST' + b'\x00' * 100, 'a.avi'),
                  ('flac', b'fLaC\x00\x00\x00\x22' + b'\x00' * 100, 'a.flac'))
        for nume, octeti, fisier in cazuri:
            with self.subTest(nume):
                r = self.urca(octeti, fisier)
                self.assertEqual(r.status_code, 415, r.get_data(as_text=True))
        self.assertEqual(self.tot_pe_disc(), [])

    def test_un_text_care_incepe_cu_id3_ramane_text(self):
        corp = self.urca_ok(b'ID3 tag-uri de verificat\n', 'note.txt', 'text/plain')
        self.assertEqual(corp['tip'], 'text/plain; charset=utf-8')

    def test_tipuri_declarate_media_in_afara_listei_dau_415(self):
        for declarat in ('video/quicktime', 'video/x-matroska', 'audio/flac', 'audio/aac', 'video/x-msvideo'):
            with self.subTest(declarat=declarat):
                self.assertEqual(self.urca(MP4, 'clip.mp4', declarat).status_code, 415)
        self.assertEqual(self.tot_pe_disc(), [])

    def test_peste_10_mb_da_413_si_sub_trece(self):
        mare = WAV + b'\x00' * (asistent.MAX_ATASAMENT - len(WAV) + 1)
        self.assertEqual(self.urca(mare, 'mare.wav', 'audio/wav').status_code, 413)
        self.assertEqual(self.urca_ok(mare[:asistent.MAX_ATASAMENT], 'la-limita.wav', 'audio/wav')['marime'], asistent.MAX_ATASAMENT)

    def test_se_serveste_inline_cu_tipul_lui_si_range(self):
        for octeti, fisier, declarat, servit, _ in TIPURI_V119:
            with self.subTest(fisier=fisier):
                id_ = self.urca_ok(octeti, fisier, declarat)['id']
                r = self.descarca(id_)
                self.assertEqual((r.status_code, r.get_data(), r.content_type), (200, octeti, servit))
                self.assertEqual(r.headers['Content-Disposition'], "inline; filename*=UTF-8''%s" % fisier)
                self.assertEqual(r.headers['Accept-Ranges'], 'bytes')
                r = self.descarca(id_, Range='bytes=4-11')
                self.assertEqual((r.status_code, r.get_data()), (206, octeti[4:12]), 'playerul sare in fisier cu Range')

    def test_mesajul_asistentului_poarta_fisiere_audio_si_video(self):
        a = self.urca_ok(WAV, 'Proba_TTS.wav', 'audio/wav')
        b = self.urca_ok(MP4, 'Montaj.mp4', 'video/mp4')
        self.assertEqual(self.scrie_asistent(tip='raspuns', text='Proba audio si video.', atasamente=[a['id'], b['id']]).status_code, 201)
        m = self.vedere()['fir'][-1]
        self.assertEqual(m['fisiere'], [{'id': a['id'], 'nume': 'Proba_TTS.wav', 'tip': 'audio/wav', 'marime': len(WAV)},
                                        {'id': b['id'], 'nume': 'Montaj.mp4', 'tip': 'video/mp4', 'marime': len(MP4)}])


class CapabilitatiV17(Baza):

    def test_get_anunta_capabilitatile_si_pastreaza_ref_tipuri(self):
        for token in (DEVICE, FULL):
            v = self.vedere(token)
            self.assertEqual(v['capabilitati'], ['ref-task', 'pasi', 'oprire', 'atasamente', 'voce', 'delta', 'evenimente', 'carduri', 'resurse', 'calculator', 'fisiere', 'loc', 'setari', 'pasi-lucru', 'surse', 'urme', 'propuneri', 'inlocuire', 'actiuni-linie', 'actiune-propusa'])
            self.assertEqual(v['ref_tipuri'], ['item', 'decizie', 'verificare', 'job', 'istoric', 'task', 'proiect', 'vault', 'stiri', 'stiri-articol'])

    def test_un_client_vechi_scrie_ca_inainte(self):
        r = self.client.post('/api/asistent/fir', json={'text': 'Fa-mi un rezumat'}, headers=self.h(DEVICE))
        self.assertEqual(r.status_code, 201)
        m = self.vedere()['fir'][0]
        self.assertEqual((m['pasi'], m['durata_s'], m['oprire_ceruta'], m['atasamente']), ([], None, None, []))
        self.assertEqual(self.scrie_asistent().status_code, 201)


class VoceV18(Baza):
    """v1.8: conversatia vocala cu Torq in acelasi fir. `POST /api/asistent/fir/voce` si `sursa: voce` pe mesajul lui Ion."""

    def setUp(self):
        super().setUp()
        self.date = []
        self.patch(fcm, 'trimite_date', lambda tokeni, date, prioritate, **kw: self.date.append((tokeni, date)) or
                   {'trimise': 1, 'erori': [], 'nregistrate': []})
        configurat = mock.patch.object(fcm, 'configurat', return_value=True)
        configurat.start()
        self.addCleanup(configurat.stop)

    def voce(self, randuri=None, conversatie='conv_1', token=DEVICE, **extra):
        corp = {'conversatie': conversatie, 'randuri': randuri if randuri is not None else [{'n': 0, 'cine': 'ion', 'text': 'Ce am azi?'}]}
        corp.update(extra)
        return self.client.post('/api/asistent/fir/voce', json=corp, headers=self.h(token))

    def voce_ok(self, *args, **kw):
        r = self.voce(*args, **kw)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()

    def fir(self):
        return self.vedere()['fir']

    def ion_voce(self, n, text='x'):
        return {'n': n, 'cine': 'ion', 'text': text}

    # ----- `sursa: voce` pe mesajul obisnuit al lui Ion

    def test_cererea_data_conducatorului_e_un_mesaj_obisnuit_nou(self):
        r = self.scrie_ion('Fa-mi un rezumat', sursa='voce')
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        m = self.noi()[0]
        self.assertEqual((m['id'], m['sursa'], m['stare'], m['via'], m['conversatie'], m['n']),
                         (r.get_json()['id'], 'voce', 'nou', 'dispozitiv', None, None))

    def test_cererea_cu_sursa_voce_intra_in_cele_30_pe_ora(self):
        for ix in range(30):
            self.assertEqual(self.scrie_ion('m%d' % ix, sursa='voce').status_code, 201)
        self.assertEqual(self.scrie_ion('a 31-a', sursa='voce').status_code, 429)

    def test_sursa_necunoscuta_ramane_400(self):
        r = self.scrie_ion(sursa='telepatie')
        self.assertEqual(r.status_code, 400)
        self.assertIn('corpul.sursa: una din scris|dictat|voce', r.get_json()['error'])

    def test_masina_nu_scrie_sursa_pe_mesajul_asistentului(self):
        for camp in ({'sursa': 'voce'}, {'conversatie': 'c1'}, {'n': 0}):
            with self.subTest(camp=camp):
                r = self.scrie_asistent(**camp)
                self.assertEqual(r.status_code, 400)
                self.assertIn('camp necunoscut', r.get_json()['error'])
        self.assertEqual(self.fir(), [])

    def test_mesajul_asistentului_obisnuit_intoarce_sursa_conversatie_si_n_null(self):
        self.scrie_asistent()
        m = self.fir()[0]
        self.assertEqual((m['sursa'], m['conversatie'], m['n']), (None, None, None))

    # ----- acces

    def test_fara_token_401_si_nimic_scris(self):
        self.assertEqual(self.voce(token=None).status_code, 401)
        self.assertEqual(self.voce(token='gresit').status_code, 401)
        self.assertEqual(self.randuri('fir.jsonl'), [])

    def test_dispozitiv_masina_si_sesiune_trec_cu_via_din_token(self):
        self.assertEqual(self.voce_ok(token=DEVICE, randuri=[self.ion_voce(0)])['adaugate'], 1)
        self.assertEqual(self.voce_ok(token=FULL, randuri=[self.ion_voce(1)])['adaugate'], 1)
        self.login()
        self.client.get('/api/asistent')
        csrf = {'X-CSRF-Token': self.client.get_cookie('csrf_token').value}
        r = self.client.post('/api/asistent/fir/voce', json={'conversatie': 'conv_1', 'randuri': [self.ion_voce(2)]}, headers=csrf)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual([(m['n'], m['via']) for m in self.fir()], [(0, 'dispozitiv'), (1, 'masina'), (2, 'sesiune')])

    def test_sesiunea_fara_csrf_e_refuzata(self):
        self.login()
        r = self.client.post('/api/asistent/fir/voce', json={'conversatie': 'c', 'randuri': [self.ion_voce(0)]})
        self.assertIn(r.status_code, (400, 403))
        self.assertEqual(self.randuri('fir.jsonl'), [])

    # ----- ce se scrie

    def test_randul_ion_e_mesaj_al_lui_ion_gata_cu_sursa_voce(self):
        r = self.voce_ok(randuri=[{'n': 3, 'cine': 'ion', 'text': 'Cat e ora?'}], conversatie='ab-12_Z')
        self.assertEqual((r['adaugate'], r['sarite'], len(r['ids'])), (1, 0, 1))
        self.assertRegex(r['ids'][0], r'^m_[0-9a-f]{6}$')
        m = self.fir()[0]
        self.assertEqual(m, {'id': r['ids'][0], 'ts': '2026-11-22T08:00:00Z', 'cine': 'ion', 'tip': 'mesaj', 'titlu': None,
                             'text': 'Cat e ora?', 'sursa': 'voce', 'item_id': None, 'task_id': None, 'link': None,
                             'butoane': [], 'raspuns_la': None, 'stare': 'gata', 'stare_detaliu': None, 'via': 'dispozitiv',
                             'ref': None, 'tinta': 'auto', 'alegere': None, 'optiuni': [], 'sugestii': [], 'actualizat': None,
                             'pasi': [], 'durata_s': None, 'oprire_ceruta': None, 'atasamente': [], 'fisiere': [], 'conversatie': 'ab-12_Z',
                             'n': 3, 'masina': None, 'raspuns': None, 'carduri': [], 'card': None, 'surse': [], 'are_detalii': False, 'inlocuit_de': None, 'rev': REV0 + 1, 'loc': 'chat'})

    def test_randul_torq_e_raspuns_al_asistentului_cu_sursa_voce(self):
        r = self.voce_ok(randuri=[{'n': 4, 'cine': 'torq', 'text': 'Sunt 8 fara zece.'}])
        m = self.fir()[0]
        self.assertEqual((m['id'], m['cine'], m['tip'], m['sursa'], m['text'], m['conversatie'], m['n']),
                         (r['ids'][0], 'asistent', 'raspuns', 'voce', 'Sunt 8 fara zece.', 'conv_1', 4))
        self.assertEqual((m['stare'], m['via'], m['butoane'], m['pasi'], m['durata_s'], m['sugestii']), (None, None, [], [], None, []))
        self.assertNotIn('push', self.randuri('fir.jsonl')[0])

    def test_randurile_voce_nu_ajung_la_conducator(self):
        self.voce_ok(randuri=[self.ion_voce(0, 'Zis in masina'), {'n': 1, 'cine': 'torq', 'text': 'Am inteles'}])
        self.assertEqual(self.noi(), [], 'fir/noi intoarce doar stare nou')
        self.scrie_ion('Un mesaj scris', sursa='scris')
        self.scrie_ion('O cerere data de Torq', sursa='voce')
        self.assertEqual([m['text'] for m in self.noi()], ['Un mesaj scris', 'O cerere data de Torq'])

    def test_conducatorul_nu_poate_schimba_un_rand_voce_gata(self):
        id_ = self.voce_ok()['ids'][0]
        self.assertEqual(self.stare(id_, 'preluat').status_code, 409)
        self.assertEqual(self.client.post('/api/asistent/fir/%s/oprire' % id_, headers=self.h(DEVICE)).status_code, 409)

    def test_torq_nu_trimite_push_nici_cu_tokenuri_inregistrate(self):
        self.assertEqual(self.token_push().status_code, 200)
        r = self.voce_ok(randuri=[self.ion_voce(0), {'n': 1, 'cine': 'torq', 'text': 'Raspuns'}])
        self.assertEqual(sorted(r), ['adaugate', 'ids', 'sarite'], 'raspunsul nu are cheia push')
        self.assertEqual(self.date, [])
        self.assertTrue(all('push' not in x for x in self.randuri('fir.jsonl')))

    def test_ordinea_in_fir_urmeaza_lui_n(self):
        r = self.voce_ok(randuri=[{'n': 2, 'cine': 'torq', 'text': 'trei'}, self.ion_voce(0, 'unu'),
                                  {'n': 1, 'cine': 'torq', 'text': 'doi'}])
        self.assertEqual([m['text'] for m in self.fir()], ['unu', 'doi', 'trei'])
        self.assertEqual(r['ids'], [m['id'] for m in self.fir()], 'ids in aceeasi ordine')

    def test_n_zero_si_text_cu_diacritice_si_linii_noi_trec(self):
        self.voce_ok(randuri=[self.ion_voce(0, 'Pornește STO\nși apoi oprește')])
        self.assertEqual(self.fir()[0]['text'], 'Pornește STO\nși apoi oprește')

    # ----- idempotenta

    def test_acelasi_corp_de_doua_ori_nu_dubleaza(self):
        randuri = [self.ion_voce(0), {'n': 1, 'cine': 'torq', 'text': 'r'}]
        prima = self.voce_ok(randuri=randuri)
        continut = self.fisier('fir.jsonl')
        a_doua = self.voce_ok(randuri=randuri)
        self.assertEqual(a_doua, {'adaugate': 0, 'sarite': 2, 'ids': []})
        self.assertEqual((prima['adaugate'], prima['sarite']), (2, 0))
        self.assertEqual(self.fisier('fir.jsonl'), continut, 'nimic nu se rescrie')
        self.assertEqual(len(self.fir()), 2)

    def test_retrimiterea_cu_randuri_noi_scrie_doar_ce_lipseste(self):
        self.voce_ok(randuri=[self.ion_voce(0, 'unu'), self.ion_voce(1, 'doi')])
        r = self.voce_ok(randuri=[self.ion_voce(1, 'doi'), self.ion_voce(2, 'trei')])
        self.assertEqual((r['adaugate'], r['sarite'], len(r['ids'])), (1, 1, 1))
        self.assertEqual([m['text'] for m in self.fir()], ['unu', 'doi', 'trei'])

    def test_cheia_e_conversatie_si_n_nu_cine_nici_textul(self):
        self.voce_ok(randuri=[self.ion_voce(0, 'unu')])
        self.assertEqual(self.voce_ok(randuri=[{'n': 0, 'cine': 'torq', 'text': 'alt text'}])['sarite'], 1)
        self.assertEqual(self.voce_ok(randuri=[self.ion_voce(0, 'unu')], conversatie='conv_2')['adaugate'], 1, 'alta conversatie, alt n 0')
        self.assertEqual([(m['conversatie'], m['text']) for m in self.fir()], [('conv_1', 'unu'), ('conv_2', 'unu')])

    def test_idempotenta_nu_depinde_de_tokenul_cu_care_se_retrimite(self):
        self.voce_ok(token=DEVICE)
        self.assertEqual(self.voce_ok(token=FULL)['sarite'], 1)

    def test_acelasi_n_de_doua_ori_in_cerere_da_400(self):
        r = self.voce(randuri=[self.ion_voce(0, 'a'), self.ion_voce(0, 'b')])
        self.assertEqual(r.status_code, 400)
        self.assertIn('corpul.randuri[1].n: duplicat', r.get_json()['error'])
        self.assertEqual(self.fir(), [])

    # ----- validare

    def test_corpuri_gresite_dau_400_cu_calea_si_nu_scriu_nimic(self):
        bun = self.ion_voce(0)
        cazuri = [
            ({'randuri': [bun]}, 'corpul.conversatie'),
            ({'conversatie': '', 'randuri': [bun]}, 'corpul.conversatie'),
            ({'conversatie': 'a' * 81, 'randuri': [bun]}, 'corpul.conversatie'),
            ({'conversatie': 'cu spatiu', 'randuri': [bun]}, 'corpul.conversatie'),
            ({'conversatie': 'a/b', 'randuri': [bun]}, 'corpul.conversatie'),
            ({'conversatie': 'conv\u0103', 'randuri': [bun]}, 'corpul.conversatie'),
            ({'conversatie': 5, 'randuri': [bun]}, 'corpul.conversatie'),
            ({'conversatie': 'c'}, 'corpul.randuri'),
            ({'conversatie': 'c', 'randuri': []}, 'corpul.randuri'),
            ({'conversatie': 'c', 'randuri': 'x'}, 'corpul.randuri'),
            ({'conversatie': 'c', 'randuri': [bun] * 0 + [self.ion_voce(i) for i in range(51)]}, 'corpul.randuri'),
            ({'conversatie': 'c', 'randuri': [bun], 'extra': 1}, 'corpul.extra'),
            ({'conversatie': 'c', 'randuri': ['x']}, 'corpul.randuri[0]'),
            ({'conversatie': 'c', 'randuri': [{'cine': 'ion', 'text': 'x'}]}, 'corpul.randuri[0].n'),
            ({'conversatie': 'c', 'randuri': [{'n': -1, 'cine': 'ion', 'text': 'x'}]}, 'corpul.randuri[0].n'),
            ({'conversatie': 'c', 'randuri': [{'n': 1.5, 'cine': 'ion', 'text': 'x'}]}, 'corpul.randuri[0].n'),
            ({'conversatie': 'c', 'randuri': [{'n': '1', 'cine': 'ion', 'text': 'x'}]}, 'corpul.randuri[0].n'),
            ({'conversatie': 'c', 'randuri': [{'n': True, 'cine': 'ion', 'text': 'x'}]}, 'corpul.randuri[0].n'),
            ({'conversatie': 'c', 'randuri': [{'n': 0, 'cine': 'asistent', 'text': 'x'}]}, 'corpul.randuri[0].cine'),
            ({'conversatie': 'c', 'randuri': [{'n': 0, 'text': 'x'}]}, 'corpul.randuri[0].cine'),
            ({'conversatie': 'c', 'randuri': [{'n': 0, 'cine': 'ion'}]}, 'corpul.randuri[0].text'),
            ({'conversatie': 'c', 'randuri': [{'n': 0, 'cine': 'ion', 'text': ''}]}, 'corpul.randuri[0].text'),
            ({'conversatie': 'c', 'randuri': [{'n': 0, 'cine': 'ion', 'text': '  \n '}]}, 'corpul.randuri[0].text'),
            ({'conversatie': 'c', 'randuri': [{'n': 0, 'cine': 'ion', 'text': 'x' * 2001}]}, 'corpul.randuri[0].text'),
            ({'conversatie': 'c', 'randuri': [{'n': 0, 'cine': 'ion', 'text': 7}]}, 'corpul.randuri[0].text'),
            ({'conversatie': 'c', 'randuri': [{'n': 0, 'cine': 'ion', 'text': 'a\x00b'}]}, 'corpul.randuri[0].text'),
            ({'conversatie': 'c', 'randuri': [{'n': 0, 'cine': 'ion', 'text': 'a\x1bb'}]}, 'corpul.randuri[0].text'),
            ({'conversatie': 'c', 'randuri': [{'n': 0, 'cine': 'ion', 'text': 'a\x7fb'}]}, 'corpul.randuri[0].text'),
            ({'conversatie': 'c', 'randuri': [{'n': 0, 'cine': 'ion', 'text': 'x', 'ts': 'azi'}]}, 'corpul.randuri[0].ts'),
            ({'conversatie': 'c', 'randuri': [self.ion_voce(0), {'n': 1, 'cine': 'torq', 'text': ''}]}, 'corpul.randuri[1].text'),
            ({'conversatie': 'c', 'randuri': [{'n': 0, 'cine': 'ion', 'text': 'a\ud83db'}]}, 'corpul.randuri[0].text'),
        ]
        for corp, cale in cazuri:
            with self.subTest(corp=str(corp)[:90]):
                r = self.client.post('/api/asistent/fir/voce', json=corp, headers=self.h(DEVICE))
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn(cale, r.get_json()['error'])
        self.assertEqual(self.randuri('fir.jsonl'), [])

    def test_corp_care_nu_e_obiect_sau_nu_e_json_da_400(self):
        for brut in ('[]', '5', 'nu e json', ''):
            with self.subTest(brut=brut):
                r = self.client.post('/api/asistent/fir/voce', data=brut, content_type='application/json', headers=self.h(DEVICE))
                self.assertEqual(r.status_code, 400)

    def test_cincizeci_de_randuri_trec_si_corpul_mare_da_413(self):
        self.assertEqual(self.voce_ok(randuri=[self.ion_voce(i, 'x' * 2000) for i in range(50)])['adaugate'], 50)
        r = self.client.post('/api/asistent/fir/voce', data=b'{"conversatie":"c","randuri":[],"x":"' + b'a' * (2 * 1024 * 1024) + b'"}',
                             content_type='application/json', headers=self.h(DEVICE))
        self.assertEqual(r.status_code, 413)

    def test_randul_respins_nu_lasa_scris_nici_un_rand_bun_din_cerere(self):
        r = self.voce(randuri=[self.ion_voce(0), {'n': 1, 'cine': 'ion', 'text': ''}])
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.fir(), [])

    # ----- limite

    def test_trei_sute_pe_ora_apoi_429_cu_retry_after_si_nimic_scris(self):
        for lot in range(6):
            self.assertEqual(self.voce_ok(randuri=[self.ion_voce(lot * 50 + i) for i in range(50)])['adaugate'], 50)
        self.acum += timedelta(minutes=10)
        r = self.voce(randuri=[self.ion_voce(300)])
        self.assertEqual(r.status_code, 429, r.get_data(as_text=True))
        self.assertEqual(r.headers['Retry-After'], '3001')                 # primele 300 au ts 08:00:00; ies la 09:00:00; acum 08:10:00
        self.assertEqual(len(self.randuri('fir.jsonl')), 300)
        self.acum += timedelta(minutes=50, seconds=1)
        self.assertEqual(self.voce_ok(randuri=[self.ion_voce(300)])['adaugate'], 1)

    def test_o_cerere_care_depaseste_se_refuza_intreaga(self):
        for lot in range(5):
            self.voce_ok(randuri=[self.ion_voce(lot * 50 + i) for i in range(50)])
        self.assertEqual(self.voce_ok(randuri=[self.ion_voce(250 + i) for i in range(40)])['adaugate'], 40)   # 290
        r = self.voce(randuri=[self.ion_voce(290 + i) for i in range(11)])                                      # 301
        self.assertEqual(r.status_code, 429)
        self.assertEqual(len(self.randuri('fir.jsonl')), 290)
        self.assertEqual(self.voce_ok(randuri=[self.ion_voce(290 + i) for i in range(10)])['adaugate'], 10)  # exact 300

    def test_randurile_sarite_nu_se_numara_si_o_retrimitere_trece_la_plafon(self):
        lot = [self.ion_voce(i) for i in range(50)]
        for k in range(6):
            self.voce_ok(randuri=[self.ion_voce(k * 50 + i) for i in range(50)])
        r = self.voce(randuri=lot)
        self.assertEqual((r.status_code, r.get_json()), (201, {'adaugate': 0, 'sarite': 50, 'ids': []}))

    def test_voce_nu_consuma_cele_30_de_mesaje_ale_lui_ion(self):
        for k in range(6):
            self.voce_ok(randuri=[self.ion_voce(k * 50 + i) for i in range(50)])
        for ix in range(30):
            self.assertEqual(self.scrie_ion('m%d' % ix).status_code, 201, 'mesajul %d' % ix)
        self.assertEqual(self.scrie_ion('a 31-a').status_code, 429)

    def test_mesajele_lui_ion_nu_consuma_limita_vocala(self):
        for ix in range(30):
            self.scrie_ion('m%d' % ix)
        for k in range(6):
            self.assertEqual(self.voce_ok(randuri=[self.ion_voce(k * 50 + i) for i in range(50)])['adaugate'], 50)

    def test_randurile_torq_intra_in_limita_vocala(self):
        for k in range(6):
            self.voce_ok(randuri=[{'n': k * 50 + i, 'cine': 'torq', 'text': 'r'} for i in range(50)])
        self.assertEqual(self.voce(randuri=[self.ion_voce(300)]).status_code, 429)

    # ----- citire

    def test_get_intoarce_conversatie_si_n_pentru_toate_tokenurile(self):
        self.voce_ok(randuri=[self.ion_voce(7), {'n': 8, 'cine': 'torq', 'text': 'r'}])
        for token in (DEVICE, FULL):
            with self.subTest(token=token):
                self.assertEqual([(m['conversatie'], m['n'], m['sursa']) for m in self.vedere(token)['fir']],
                                 [('conv_1', 7, 'voce'), ('conv_1', 8, 'voce')])

    def test_capabilitatea_voce_in_get(self):
        for token in (DEVICE, FULL):
            self.assertIn('voce', self.vedere(token)['capabilitati'])

    def test_randurile_voce_si_cele_scrise_se_amesteca_in_acelasi_fir(self):
        self.scrie_ion('Scris')
        self.voce_ok(randuri=[self.ion_voce(0, 'Zis')])
        self.assertEqual([(m['text'], m['sursa']) for m in self.fir()], [('Scris', 'scris'), ('Zis', 'voce')])


# --------------------------------------------------------------------------- v1.9: citire ieftina (rev, ?dupa=, ETag)

class CitireIeftinaV19(Baza):
    """v1.9: fiecare rand din fir poarta `rev` (creste cand continutul se schimba); `GET /api/asistent?dupa=<rev>` intoarce doar
    randurile schimbate; `ETag` slab pe corp (fara `acum`) si 304 la `If-None-Match`."""

    def citeste(self, query=None, token=DEVICE, **antete):
        return self.client.get('/api/asistent', query_string=query, headers=dict(self.h(token), **antete))

    def ion(self, text='mesaj'):
        r = self.scrie_ion(text)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['id']

    def asistent(self, **camp):
        r = self.scrie_asistent(**camp)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['id']

    def rev(self, id_):
        return self.revuri()[id_]

    def revuri(self):
        return {m['id']: m['rev'] for m in self.vedere()['fir']}

    # ----- rev

    def test_fiecare_scriere_da_un_rev_nou_chiar_cu_ceasul_fixat(self):
        a, b, c = self.ion('a'), self.ion('b'), self.asistent()
        self.assertEqual([self.rev(x) for x in (a, b, c)], [REV0 + 1, REV0 + 2, REV0 + 3])
        self.assertEqual(self.vedere()['fir_rev'], REV0 + 3)

    def test_ceasul_dat_inapoi_nu_strica_ordinea(self):
        a = self.ion('a')
        self.acum = ACUM - timedelta(days=2)
        b = self.ion('b')
        self.assertGreater(self.rev(b), self.rev(a))

    def test_doar_randul_schimbat_primeste_rev_nou(self):
        a, b = self.ion('a'), self.ion('b')
        inainte = self.revuri()
        self.assertEqual(self.stare(a, 'preluat').status_code, 200)
        dupa = self.revuri()
        self.assertEqual(dupa[b], inainte[b], 'randul neatins isi pastreaza rev-ul')
        self.assertGreater(dupa[a], inainte[a])
        self.assertEqual(self.vedere()['fir_rev'], dupa[a])

    def test_o_scriere_fara_schimbare_nu_misca_rev(self):
        a = self.ion('a')
        self.stare(a, 'preluat')
        inainte = self.revuri()
        self.assertEqual(self.stare(a, 'preluat').status_code, 200, 'aceeasi stare a doua oara: reincercare')
        self.assertEqual(self.revuri(), inainte)

    def test_stop_editarea_si_raspunsul_la_intrebare_schimba_rev(self):
        ion = self.ion('fa ceva')
        r0 = self.rev(ion)
        self.assertEqual(self.client.post('/api/asistent/fir/%s/oprire' % ion, headers=self.h(DEVICE)).status_code, 202)
        self.assertGreater(self.rev(ion), r0, 'Stop')
        lucreaza = self.asistent(tip='lucreaza', text='pas 1')
        l0 = self.rev(lucreaza)
        r = self.client.put('/api/asistent/fir/%s' % lucreaza, json={'text': 'pas 2'}, headers=self.h(FULL))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertGreater(self.rev(lucreaza), l0, 'editare pe loc')
        intrebare = self.asistent(tip='intrebare', text='care?', optiuni=[{'id': 'a', 'eticheta': 'A'}])
        q0 = self.rev(intrebare)
        r = self.scrie_ion('A', raspuns_la=intrebare, alegere='a')
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertGreater(self.rev(intrebare), q0, 'intrebarea primeste `raspuns`')
        self.assertGreater(self.rev(r.get_json()['id']), self.rev(intrebare))

    def test_un_rand_vechi_fara_rev_are_rev_0_pana_la_prima_scriere(self):
        self.scrie_randuri('fir.jsonl', [{'id': 'm_%06x' % i, 'ts': '2026-11-20T08:00:00Z', 'cine': 'asistent', 'tip': 'info',
                                          'text': 'vechi %d' % i} for i in range(3)])
        v = self.vedere()
        self.assertEqual(([m['rev'] for m in v['fir']], v['fir_rev'], v['fir_delta']), ([0, 0, 0], 0, False))
        self.assertEqual(len(self.citeste({'dupa': 5}).get_json()['fir']), 3, 'dupa > fir_rev: raspuns complet')
        self.asistent(text='nou')
        revuri = [m['rev'] for m in self.vedere()['fir']]
        self.assertTrue(all(r > 0 for r in revuri) and revuri == sorted(set(revuri)), revuri)

    # ----- ?dupa=

    def test_dupa_intoarce_doar_randurile_cu_rev_mai_mare(self):
        a, b = self.ion('a'), self.ion('b')
        v = self.vedere()
        self.assertEqual((v['fir_delta'], [m['id'] for m in v['fir']]), (False, [a, b]))
        c = self.asistent()
        self.stare(a, 'preluat')
        d = self.citeste({'dupa': v['fir_rev']}).get_json()
        self.assertEqual((d['fir_delta'], [m['id'] for m in d['fir']]), (True, [a, c]), 'ordinea firului, nu a modificarii')
        self.assertEqual(d['fir_rev'], self.vedere()['fir_rev'])
        self.assertEqual(d['fir'][0]['stare'], 'preluat')

    def test_dupa_cat_fir_rev_da_fir_gol_si_pastreaza_restul_vederii(self):
        self.pune_ok(item())
        self.ion('a')
        v = self.vedere()
        d = self.citeste({'dupa': v['fir_rev']}).get_json()
        self.assertEqual((d['fir'], d['fir_delta'], d['fir_rev']), ([], True, v['fir_rev']))
        for camp in ('registru', 'veghe', 'masini', 'actiuni_in_asteptare', 'push', 'capabilitati', 'ref_tipuri'):
            self.assertEqual(d[camp], v[camp], camp)

    def test_dupa_0_lipsa_sau_din_viitor_dau_raspuns_complet(self):
        self.ion('a')
        self.ion('b')
        rev = self.vedere()['fir_rev']
        for query in (None, {'dupa': '0'}, {'dupa': str(rev + 1)}, {'dupa': '999999999999999'}):
            with self.subTest(query=query):
                d = self.citeste(query).get_json()
                self.assertEqual((len(d['fir']), d['fir_delta']), (2, False))

    def test_dupa_invalid_da_400(self):
        for dupa in ('-1', 'abc', '1.5', '', '1' * 16, '١٢٣'):
            with self.subTest(dupa=dupa):
                r = self.citeste({'dupa': dupa})
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn('dupa', r.get_json()['error'])

    def test_delta_ramane_in_fereastra_celor_100(self):
        vechi = self.ion('vechi')
        for i in range(105):
            self.asistent(text='m%d' % i)
        rev = self.vedere()['fir_rev']
        self.stare(vechi, 'preluat')                                  # un rand iesit din fereastra se schimba
        d = self.citeste({'dupa': rev}).get_json()
        self.assertEqual(d['fir'], [], 'randul schimbat nu e in cele 100 din vedere')
        self.assertGreater(d['fir_rev'], rev)

    def test_clientul_care_tine_delta_ajunge_la_acelasi_fir_ca_citirea_completa(self):
        def contopeste(fir, delta):
            pe_id = {m['id']: m for m in fir}
            for m in delta:
                pe_id[m['id']] = m
            return list(pe_id.values())[-100:]
        client = self.vedere()
        fir, rev = client['fir'], client['fir_rev']
        pasi = [
            lambda: self.ion('prima'),
            lambda: self.asistent(text='raspuns'),
            lambda: self.stare(self.noi(FULL)[0]['id'], 'preluat'),
            lambda: self.asistent(tip='lucreaza', text='lucrez'),
            lambda: self.client.post('/api/asistent/fir/%s/oprire' % self.ultimul('ion'), headers=self.h(DEVICE)),
            lambda: self.client.put('/api/asistent/fir/%s/detalii' % self.ultimul('asistent'), json={'detalii': '# D'}, headers=self.h(FULL)),
            lambda: self.ion('a doua'),
        ]
        for ix, pas in enumerate(pasi):
            pas()
            d = self.citeste({'dupa': rev}).get_json()
            self.assertTrue(d['fir'], 'pasul %d a schimbat ceva' % ix)
            fir, rev = contopeste(fir, d['fir']), d['fir_rev']
            self.assertEqual(fir, self.vedere()['fir'], 'dupa pasul %d' % ix)

    def ultimul(self, cine):
        return [m for m in self.vedere()['fir'] if m['cine'] == cine][-1]['id']

    # ----- ETag

    def test_raspunsul_are_etag_slab_si_cache_control_private_no_cache(self):
        r = self.citeste()
        self.assertEqual(r.status_code, 200)
        self.assertRegex(r.headers['ETag'], r'^W/"[0-9a-f]{20}"$')
        self.assertEqual(r.headers['Cache-Control'], 'private, no-cache')

    def test_etag_nu_depinde_de_acum_dar_depinde_de_continut(self):
        self.ion('a')
        e1 = self.citeste().headers['ETag']
        self.acum = ACUM + timedelta(seconds=30)
        self.assertEqual(self.citeste().headers['ETag'], e1, 'doar `acum` s-a schimbat')
        self.asistent()
        self.assertNotEqual(self.citeste().headers['ETag'], e1)

    def test_etag_se_schimba_cu_vechimea_registrului_si_cu_prezenta(self):
        self.pune_ok(item())
        e1 = self.citeste().headers['ETag']
        self.acum = ACUM + timedelta(minutes=2)
        e2 = self.citeste().headers['ETag']
        self.assertNotEqual(e1, e2, 'vechime_min a crescut')
        r = self.client.put('/api/asistent/prezenta/ionpc', json={'activ': True, 'idle_s': 5}, headers=self.h(FULL))
        self.assertEqual(r.status_code, 200)
        self.assertNotEqual(self.citeste().headers['ETag'], e2)

    def test_if_none_match_potrivit_da_304_fara_corp(self):
        self.ion('a')
        etag = self.citeste().headers['ETag']
        r = self.citeste(**{'If-None-Match': etag})
        self.assertEqual((r.status_code, r.get_data()), (304, b''))
        self.assertEqual(r.headers['ETag'], etag)
        self.assertEqual(r.headers['Cache-Control'], 'private, no-cache')
        self.assertEqual(self.citeste(**{'If-None-Match': etag.replace('W/', '')}).status_code, 304, 'si fara W/')
        self.assertEqual(self.citeste(**{'If-None-Match': '"alt", ' + etag}).status_code, 304, 'dintr-o lista')

    def test_if_none_match_vechi_sau_strain_da_200_complet(self):
        self.ion('a')
        etag = self.citeste().headers['ETag']
        self.asistent()
        for inm in (etag, 'W/"nu-e-asta"', '"x"'):
            with self.subTest(inm=inm):
                r = self.citeste(**{'If-None-Match': inm})
                self.assertEqual((r.status_code, len(r.get_json()['fir'])), (200, 2))

    def test_304_si_pentru_forma_delta(self):
        self.ion('a')
        rev = self.vedere()['fir_rev']
        r = self.citeste({'dupa': rev})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.citeste({'dupa': rev}, **{'If-None-Match': r.headers['ETag']}).status_code, 304)
        self.ion('b')
        self.assertEqual(self.citeste({'dupa': rev}, **{'If-None-Match': r.headers['ETag']}).status_code, 200)

    def test_etag_la_fiecare_identitate_si_304_nu_ocoleste_autentificarea(self):
        self.ion('a')
        etag = self.citeste().headers['ETag']
        for token in (DEVICE, FULL):
            self.assertEqual(self.citeste(token=token, **{'If-None-Match': etag}).status_code, 304)
        for token in (None, 'gresit'):
            r = self.citeste(token=token, **{'If-None-Match': etag})
            self.assertEqual(r.status_code, 401, 'un ETag cunoscut nu inlocuieste tokenul')
        self.login()
        self.assertEqual(self.client.get('/api/asistent', headers={'If-None-Match': etag}).status_code, 304)

    def test_capabilitatea_delta_in_get(self):
        for token in (DEVICE, FULL):
            self.assertIn('delta', self.vedere(token)['capabilitati'])

    def test_un_fir_vechi_fara_rev_primeste_rev_crescator_la_prima_scriere_pe_toate_randurile(self):
        n = 2 * asistent.FIR_IN_VEDERE + 50
        self.scrie_randuri('fir.jsonl', [{'id': 'm_%06x' % i, 'ts': '2026-11-20T08:00:00Z', 'cine': 'asistent', 'tip': 'info',
                                          'text': 'vechi %d' % i} for i in range(n)])
        self.asistent(text='nou')
        randuri = self.randuri('fir.jsonl')
        self.assertEqual(len(randuri), n + 1)
        revuri = [r['rev'] for r in randuri]
        self.assertEqual(revuri, sorted(set(revuri)), 'toate au rev, crescator in ordinea firului')
        self.assertEqual(revuri[0], REV0 + 1)


# --------------------------------------------------------------------------- v1.9: fluxul de evenimente

class EvenimenteV19(Baza):
    """`GET /api/asistent/evenimente` (SSE). Ceasul fluxului (`_monoton`, `_somn`) e inlocuit ca la `Live`: `self.t` avanseaza doar
    cand fluxul „doarme”, iar `self.la(t, fn)` ruleaza `fn` cand ceasul trece de `t` (o scriere facuta de alt client in mijlocul
    fluxului). Raspunsul testului e bufferat, deci fluxul trebuie sa se si termine: plafonul de timp e coborat la 20 s."""

    def setUp(self):
        super().setUp()
        self.t = 0.0
        self.programate = []
        self.patch(asistent, '_monoton', lambda: self.t)
        self.patch(asistent, '_somn', self.somn)
        self.patch(asistent, 'FLUX_EV_TOTAL_S', 20)
        self.masina = self.app_module.app.test_client()          # al doilea client: scrierile din mijlocul fluxului

    def somn(self, secunde):
        self.t += secunde
        gata = [p for p in self.programate if p[0] <= self.t]
        self.programate = [p for p in self.programate if p[0] > self.t]
        for _, fn in gata:
            fn()

    def la(self, t, fn):
        self.programate.append((t, fn))

    def flux(self, query=None, token=DEVICE, ultim=None, fire=True):
        antete = self.h(token)
        if ultim is not None:
            antete['Last-Event-ID'] = str(ultim)
        return self.client.get('/api/asistent/evenimente', headers=antete, query_string=query,
                               environ_overrides={'wsgi.multithread': fire})

    @staticmethod
    def blocuri(r):
        return [b.split('\n') for b in r.get_data(as_text=True).split('\n\n') if b]

    @staticmethod
    def data(bloc):
        return json.loads(next(l for l in bloc if l.startswith('data: '))[len('data: '):])

    def tipuri(self, r):
        """Numele evenimentelor, in ordine (fara `retry` si `: ping`)."""
        return [next(l for l in b if l.startswith('event: '))[7:] for b in self.blocuri(r) if any(l.startswith('event: ') for l in b)]

    def ion(self, text='mesaj', **camp):
        r = self.scrie_ion(text, **camp)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['id']

    def asistent(self, client=None, **camp):
        r = (client or self.client).post('/api/asistent/fir', json=dict({'cine': 'asistent', 'tip': 'info', 'text': 'Salut'}, **camp),
                                         headers=self.h(FULL))
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['id']

    def fir_rev(self):
        return self.vedere()['fir_rev']

    def pune_live(self, id_, text='Salut', **camp):
        return self.masina.put('/api/asistent/fir/%s/live' % id_, json=dict({'text': text, 'gata': False}, **camp), headers=self.h(FULL))

    def test_un_flux_fara_schimbari_intreaba_doar_max_rev_pe_o_singura_conexiune(self):
        """v49: schimbarea firului se afla dintr-un `max(rev)` pe o conexiune tinuta deschisa; fereastra se reciteste doar la conectare si la
        reverificarea de 10 s, nu la fiecare tact de 0,5 s."""
        self.ion('vechi')
        with mock.patch.object(asistent_fir, 'fereastra', wraps=asistent_fir.fereastra) as fereastra, \
                mock.patch.object(asistent_fir, 'max_rev', wraps=asistent_fir.max_rev) as max_rev, \
                mock.patch.object(asistent_fir, 'conexiune', wraps=asistent_fir.conexiune) as conexiune:
            r = self.flux()
            r.get_data()                                         # raspunsul curge cand e citit: fluxul ruleaza aici, sub mock
        self.assertEqual(self.tipuri(r), ['conectat'])
        self.assertEqual(conexiune.call_count, 1, 'o conexiune cat dureaza fluxul')
        self.assertEqual(fereastra.call_count, 2, 'la conectare si la 10 s (plasa de siguranta), nu la fiecare tact')
        self.assertLessEqual(max_rev.call_count, 45, '40 de tacturi de 0,5 s, plus citirile ferestrei')

    def test_o_scriere_in_mijlocul_fluxului_reciteste_fereastra_o_data(self):
        self.ion('vechi')
        self.la(3.0, lambda: self.asistent(client=self.masina, text='Nou'))
        with mock.patch.object(asistent_fir, 'fereastra', wraps=asistent_fir.fereastra) as fereastra:
            r = self.flux()
            r.get_data()
        self.assertEqual(self.tipuri(r), ['conectat', 'mesaj'])
        self.assertEqual(fereastra.call_count, 3, 'conectare, schimbarea de la 3 s, reverificarea de la 10 s')

    def test_conexiunea_fluxului_se_inchide_cand_fluxul_se_termina(self):
        self.ion('vechi')
        conexiuni = []
        original = asistent_fir.conexiune

        def urmareste(*a, **k):
            c = original(*a, **k)
            conexiuni.append(c)
            return c
        with mock.patch.object(asistent_fir, 'conexiune', urmareste):
            self.flux().get_data()
        self.assertEqual(len(conexiuni), 1)
        with self.assertRaises(sqlite3.ProgrammingError):
            conexiuni[0].execute('SELECT 1')

    # ----- antete, conectare, cursor

    def test_antete_retry_si_conectat_fara_cursor(self):
        self.ion('vechi')
        r = self.flux()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers['Content-Type'], 'text/event-stream; charset=utf-8')
        self.assertEqual(r.headers['Cache-Control'], 'no-cache')
        self.assertEqual(r.headers['X-Accel-Buffering'], 'no')
        blocuri = self.blocuri(r)
        self.assertEqual(blocuri[0], ['retry: 2000'])
        self.assertEqual(blocuri[1][0], 'event: conectat')
        self.assertNotIn('id: ', r.get_data(as_text=True).split('event: conectat')[0], 'conectat nu are id')
        self.assertEqual(self.data(blocuri[1]), {'fir_rev': self.fir_rev()})
        self.assertEqual(self.tipuri(r), ['conectat'], 'nimic din ce era deja in fir')

    def test_mesajul_nou_vine_cu_id_rev_si_forma_din_get(self):
        self.ion('vechi')
        self.la(1.0, lambda: self.asistent(client=self.masina, text='Nou', tip='raspuns'))
        r = self.flux()
        blocuri = self.blocuri(r)
        mesaje = [b for b in blocuri if 'event: mesaj' in b]
        self.assertEqual(len(mesaje), 1)
        noul = self.vedere()['fir'][-1]
        self.assertEqual(mesaje[0][0], 'id: %d' % noul['rev'])
        self.assertEqual(self.data(mesaje[0]), noul)
        self.assertEqual(self.data(mesaje[0])['text'], 'Nou')

    def test_dupa_la_conectare_trimite_ce_a_ratat_clientul_in_ordinea_rev(self):
        a = self.ion('a')
        self.ion('b')
        rev = self.fir_rev()
        self.stare(a, 'preluat')                                   # a: rev nou, dupa b
        c = self.asistent()
        r = self.flux({'dupa': rev})
        mesaje = [b_ for b_ in self.blocuri(r) if 'event: mesaj' in b_]
        self.assertEqual([self.data(m)['id'] for m in mesaje], [a, c])
        ids = [int(m[0][4:]) for m in mesaje]
        self.assertEqual(ids, sorted(ids))
        self.assertEqual(self.data(mesaje[0])['stare'], 'preluat')
        self.assertEqual(self.data(mesaje[0])['rev'], ids[0])

    def test_last_event_id_are_intaietate_fata_de_dupa(self):
        a, b = self.ion('a'), self.ion('b')
        rev_a = self.rev_al(a)
        r = self.flux({'dupa': 0 + 1}, ultim=rev_a)
        self.assertEqual([self.data(m)['id'] for m in self.blocuri(r) if 'event: mesaj' in m], [b])

    def rev_al(self, id_):
        return {m['id']: m['rev'] for m in self.vedere()['fir']}[id_]

    def test_reluarea_cu_last_event_id_nu_repeta_nimic(self):
        self.la(1.0, lambda: self.asistent(client=self.masina, text='unu'))
        self.la(2.0, lambda: self.asistent(client=self.masina, text='doi'))
        primul = self.blocuri(self.flux())
        ids = [int(b[0][4:]) for b in primul if 'event: mesaj' in b]
        self.assertEqual(len(ids), 2)
        self.t, self.programate = 0.0, []
        self.la(1.0, lambda: self.asistent(client=self.masina, text='trei'))
        al_doilea = self.blocuri(self.flux(ultim=ids[0]))
        self.assertEqual([self.data(b)['text'] for b in al_doilea if 'event: mesaj' in b], ['doi', 'trei'])

    def test_cursor_din_viitor_da_resetare_si_continua_de_la_fir_rev(self):
        self.ion('a')
        rev = self.fir_rev()
        self.la(1.0, lambda: self.asistent(client=self.masina, text='dupa'))
        r = self.flux({'dupa': rev + 10 ** 6})
        self.assertEqual(self.tipuri(r), ['resetare', 'mesaj'])
        self.assertEqual(self.data(self.blocuri(r)[1]), {'fir_rev': rev})

    def test_dupa_invalid_da_400_iar_last_event_id_prost_se_ignora(self):
        for dupa in ('-1', 'x', '1.5', '', '9' * 16):
            with self.subTest(dupa=dupa):
                self.assertEqual(self.flux({'dupa': dupa}).status_code, 400)
        self.ion('a')
        for ultim in ('abc', '-5', '1.5'):
            with self.subTest(ultim=ultim):
                self.assertEqual(self.tipuri(self.flux(ultim=ultim)), ['conectat'], 'ca fara cursor')

    # ----- ce se schimba in fir

    def test_stare_stop_editare_si_raspuns_la_intrebare_ajung_ca_mesaj(self):
        ion = self.ion('fa ceva')
        lucreaza = self.asistent(tip='lucreaza', text='pas 1')
        intrebare = self.asistent(tip='intrebare', text='care?', optiuni=[{'id': 'a', 'eticheta': 'A'}])
        self.la(1.0, lambda: self.masina.post('/api/asistent/fir/%s/stare' % ion, json={'stare': 'preluat'}, headers=self.h(FULL)))
        self.la(2.0, lambda: self.masina.post('/api/asistent/fir/%s/oprire' % ion, headers=self.h(DEVICE)))
        self.la(3.0, lambda: self.masina.put('/api/asistent/fir/%s' % lucreaza, json={'text': 'pas 2'}, headers=self.h(FULL)))
        self.la(4.0, lambda: self.masina.post('/api/asistent/fir', json={'text': 'A', 'raspuns_la': intrebare, 'alegere': 'a'},
                                              headers=self.h(DEVICE)))
        r = self.flux()
        mesaje = [self.data(b) for b in self.blocuri(r) if 'event: mesaj' in b]
        self.assertEqual([(m['id'], m.get('stare'), bool(m['oprire_ceruta']), m['text']) for m in mesaje[:3]],
                         [(ion, 'preluat', False, 'fa ceva'), (ion, 'preluat', True, 'fa ceva'), (lucreaza, None, False, 'pas 2')])
        ultimele = {m['id']: m for m in mesaje}
        self.assertEqual(ultimele[intrebare]['raspuns']['optiune'], 'a', 'intrebarea primeste raspunsul')
        self.assertEqual(len(mesaje), 5, [m['id'] for m in mesaje])
        ids = [m['rev'] for m in mesaje]
        self.assertEqual(ids, sorted(ids))

    def test_un_rand_din_afara_celor_100_nu_se_trimite(self):
        vechi = self.ion('vechi')
        for i in range(105):
            self.asistent(text='m%d' % i)
        self.la(1.0, lambda: self.masina.post('/api/asistent/fir/%s/stare' % vechi, json={'stare': 'preluat'}, headers=self.h(FULL)))
        self.assertEqual(self.tipuri(self.flux()), ['conectat'])

    def test_plasa_de_siguranta_reciteste_firul_fara_schimbare_de_semnatura(self):
        self.patch(asistent, '_semnatura', lambda nume: (1, 1, 1))
        self.la(2.0, lambda: self.asistent(client=self.masina, text='ascuns'))
        r = self.flux()
        self.assertEqual(self.tipuri(r), ['conectat', 'mesaj'])
        mesaj_la = [b for b in self.blocuri(r) if 'event: mesaj' in b]
        self.assertEqual(self.data(mesaj_la[0])['text'], 'ascuns')

    # ----- live

    def test_live_cat_se_scrie_si_se_opreste_la_gata(self):
        ion = self.ion('intreaba')
        self.la(1.0, lambda: self.pune_live(ion, 'Incep', unealta='stare'))
        self.la(2.0, lambda: self.pune_live(ion, 'Incep si continui'))
        self.la(3.0, lambda: self.pune_live(ion, 'Incep si continui pana la capat', gata=True))
        self.la(4.0, lambda: self.pune_live(ion, 'ignorat'))               # dupa gata: 409, fisierul ramane
        r = self.flux()
        live = [b for b in self.blocuri(r) if 'event: live' in b]
        self.assertEqual([self.data(b)['seq'] for b in live], [1, 2, 3])
        self.assertEqual([self.data(b)['gata'] for b in live], [False, False, True])
        self.assertTrue(all(not b[0].startswith('id: ') for b in live), 'live nu are id: nu strica Last-Event-ID')
        self.assertEqual(self.data(live[0]), {'id': ion, 'text': 'Incep', 'unealta': 'stare', 'gata': False, 'seq': 1,
                                              'la': '2026-11-22T08:00:00Z'})

    def test_la_conectare_live_in_lucru_se_trimite_iar_cel_terminat_nu(self):
        in_lucru, terminat = self.ion('a'), self.ion('b')
        self.assertEqual(self.pune_live(in_lucru, 'pe jumatate').status_code, 200)
        self.assertEqual(self.pune_live(terminat, 'gata de mult', gata=True).status_code, 200)
        r = self.flux({'dupa': self.fir_rev()})
        live = [self.data(b) for b in self.blocuri(r) if 'event: live' in b]
        self.assertEqual([(l['id'], l['text']) for l in live], [(in_lucru, 'pe jumatate')])

    def test_live_al_unui_mesaj_care_a_trecut_pe_gata_in_fir_ajunge_totusi(self):
        ion = self.ion('a')
        self.assertEqual(self.pune_live(ion, 'scriu').status_code, 200)
        self.la(1.0, lambda: (self.pune_live(ion, 'scriu tot', gata=True),
                              self.masina.post('/api/asistent/fir/%s/stare' % ion, json={'stare': 'gata'}, headers=self.h(FULL))))
        r = self.flux({'dupa': self.fir_rev()})
        self.assertEqual([self.data(b)['seq'] for b in self.blocuri(r) if 'event: live' in b], [1, 2])
        self.assertEqual([self.data(b)['stare'] for b in self.blocuri(r) if 'event: mesaj' in b], ['gata'])

    # ----- registru, actiuni

    def test_registrul_si_actiunile_schimbate_dau_schimbat(self):
        self.la(1.0, lambda: self.masina.put('/api/asistent/registru', json=registru(item()), headers=self.h(FULL)))
        self.la(2.0, lambda: self.masina.post('/api/asistent/actiune', json={'item_id': 'torqa:task-9', 'actiune': 'gata'},
                                              headers=self.h(DEVICE)))
        r = self.flux()
        self.assertEqual([self.data(b) for b in self.blocuri(r) if 'event: schimbat' in b], [{'ce': 'registru'}, {'ce': 'actiuni'}])

    def test_registrul_deja_existent_nu_da_schimbat_la_conectare(self):
        self.pune_ok(item())
        self.assertEqual(self.tipuri(self.flux()), ['conectat'])

    # ----- ping, durata

    def test_ping_la_15_s_fara_nimic_si_inchidere_la_plafon(self):
        r = self.flux()
        text = r.get_data(as_text=True)
        self.assertEqual(text.count(': ping\n\n'), 1, text)
        self.assertGreaterEqual(self.t, 20.0)
        self.assertLess(self.t, 21.0)

    def test_evenimentul_amana_pingul(self):
        self.la(10.0, lambda: self.asistent(client=self.masina))
        text = self.flux().get_data(as_text=True)
        self.assertEqual(text.count(': ping\n\n'), 0, 'un eveniment la 10 s: urmatorul ping la 25 s, dupa plafon')

    # ----- mai multe fluxuri, fire, loc

    def test_mai_multe_fluxuri_deodata_sunt_permise(self):
        generatoare = [asistent._flux_evenimente(None, True) for _ in range(3)]
        try:
            for g in generatoare:
                self.assertEqual(next(g), 'retry: 2000\n\n')
            self.assertEqual(asistent._fluxuri_ev['n'], 3)
            for g in generatoare:
                self.assertTrue(next(g).startswith('event: conectat'))
        finally:
            for g in generatoare:
                g.close()
        self.assertEqual(asistent._fluxuri_ev['n'], 0, 'locurile s-au eliberat la inchidere')

    def test_peste_plafonul_pe_proces_primeste_ocupat_prea_multe(self):
        self.patch(asistent, 'FLUXURI_EV_MAX', 2)
        deschise = [asistent._flux_evenimente(None, True) for _ in range(2)]
        for g in deschise:
            next(g)
        try:
            r = self.flux()
            self.assertEqual(r.status_code, 200)
            self.assertEqual(self.blocuri(r), [['retry: 2000'], ['event: ocupat', 'data: {"motiv":"prea_multe"}']])
            deschise[0].close()
            self.assertEqual(self.tipuri(self.flux())[0], 'conectat', 'un loc eliberat se poate lua din nou')
        finally:
            for g in deschise:
                g.close()
        self.assertEqual(asistent._fluxuri_ev['n'], 0)

    def test_fara_fire_sub_un_worker_sync_fluxul_nu_se_deschide(self):
        r = self.flux(fire=False)
        self.assertEqual(self.blocuri(r), [['retry: 2000'], ['event: ocupat', 'data: {"motiv":"fara_fire"}']])
        self.assertEqual(asistent._fluxuri_ev['n'], 0)
        self.assertEqual(self.t, 0.0, 'nu doarme')

    def test_fluxul_abandonat_de_client_elibereaza_locul(self):
        g = asistent._flux_evenimente(None, True)
        next(g)
        next(g)
        self.assertEqual(asistent._fluxuri_ev['n'], 1)
        g.close()
        self.assertEqual(asistent._fluxuri_ev['n'], 0)

    def test_un_generator_care_nu_a_pornit_nu_tine_loc(self):
        g = asistent._flux_evenimente(None, True)
        self.assertEqual(asistent._fluxuri_ev['n'], 0)
        g.close()
        self.assertEqual(asistent._fluxuri_ev['n'], 0)

    def test_fluxul_vechi_si_cel_nou_nu_isi_iau_locul(self):
        id_ = self.ion('a')
        self.pune_live(id_, 'x', gata=True)
        loc = asistent._ia_locul_fluxului()                        # fluxul vechi, deschis in alt worker
        try:
            self.assertEqual(self.tipuri(self.flux())[0], 'conectat')
        finally:
            asistent._lasa_locul_fluxului(loc)
        g = asistent._flux_evenimente(None, True)
        next(g)
        try:
            r = self.client.get('/api/asistent/fir/%s/live/flux' % id_, headers=dict(self.h(DEVICE), **{'Last-Event-ID': '0'}))
            self.assertEqual(r.status_code, 200)
            self.assertIn('event: live', r.get_data(as_text=True), 'fluxul vechi merge cat ruleaza unul nou')
        finally:
            g.close()

    # ----- acces

    def test_acces_sesiune_dispozitiv_masina_si_401_fara_token(self):
        self.assertEqual(self.flux(token=None).status_code, 401)
        self.assertEqual(self.flux(token='gresit').status_code, 401)
        for token in (DEVICE, FULL):
            self.assertEqual(self.tipuri(self.flux(token=token))[0], 'conectat', token)
        self.login()
        r = self.client.get('/api/asistent/evenimente', environ_overrides={'wsgi.multithread': True})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.tipuri(r)[0], 'conectat')

    def test_fluxul_curge_la_fel_cu_antetele_cors_ale_aplicatiei(self):
        """cors.py: originea WebView-ului primeste antetele pe raspunsul fluxului, iar fluxul ramane acelasi (conectat, apoi
        mesajul scris de alt client in mijlocul lui, cu id si rev), cu antetele SSE neatinse."""
        self.ion('vechi')
        self.la(1.0, lambda: self.asistent(client=self.masina, text='Nou', tip='raspuns'))
        antete = self.h(DEVICE)
        antete['Origin'] = 'https://localhost'
        r = self.client.get('/api/asistent/evenimente', headers=antete, environ_overrides={'wsgi.multithread': True})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers['Access-Control-Allow-Origin'], 'https://localhost')
        self.assertEqual(r.headers['Access-Control-Expose-Headers'], 'ETag')
        self.assertIn('Origin', r.headers['Vary'])
        self.assertNotIn('Access-Control-Allow-Credentials', r.headers)
        self.assertEqual(r.headers['Content-Type'], 'text/event-stream; charset=utf-8')
        self.assertEqual(r.headers['Cache-Control'], 'no-cache')
        self.assertEqual(r.headers['X-Accel-Buffering'], 'no')
        self.assertEqual(self.tipuri(r), ['conectat', 'mesaj'])
        mesaj = next(b for b in self.blocuri(r) if 'event: mesaj' in b)
        self.assertTrue(any(l.startswith('id: ') for l in mesaj))
        self.assertEqual(self.data(mesaj)['text'], 'Nou')

    def test_capabilitatea_evenimente_in_get(self):
        for token in (DEVICE, FULL):
            self.assertIn('evenimente', self.vedere(token)['capabilitati'])

    # ----- oprirea serverului

    @unittest.skipUnless(hasattr(signal, 'SIGUSR1'), 'fara SIGUSR1 pe aceasta platforma')
    def test_oprirea_serverului_inchide_fluxurile_si_cheama_handlerul_de_dinainte(self):
        """Gunicorn gthread asteapta `--graceful-timeout` (30 s) cat e un flux deschis: fiecare deploy ar sta atat.
        `_urmareste_oprirea` lanteste un handler care pune `_apagare`; fluxurile se inchid la urmatorul pas."""
        chemat = []
        vechi = signal.signal(signal.SIGUSR1, lambda sig, cadru: chemat.append(sig))
        self.addCleanup(signal.signal, signal.SIGUSR1, vechi)
        self.addCleanup(asistent._apagare.clear)
        self.assertTrue(asistent._urmareste_oprirea(signal.SIGUSR1))
        g, vechi_flux = asistent._flux_evenimente(None, True), asistent._flux_live('m_000000', 0)
        self.assertEqual(next(g), 'retry: 2000\n\n')
        self.assertEqual(next(vechi_flux), 'retry: 2000\n\n')
        signal.getsignal(signal.SIGUSR1)(signal.SIGUSR1, None)
        self.assertEqual(chemat, [signal.SIGUSR1], 'handlerul de dinainte (cel al serverului) tot se cheama')
        self.assertTrue(asistent._apagare.is_set())
        self.assertEqual(list(g), [], 'fluxul nou se termina')
        self.assertEqual(list(vechi_flux), [])
        self.assertEqual(asistent._fluxuri_ev['n'], 0, 'locul s-a eliberat')

    @unittest.skipUnless(hasattr(signal, 'SIGUSR1'), 'fara SIGUSR1 pe aceasta platforma')
    def test_dupa_oprire_un_flux_nou_se_inchide_imediat(self):
        self.addCleanup(asistent._apagare.clear)
        asistent._apagare.set()
        self.assertEqual(list(asistent._flux_evenimente(None, True))[1:], [], 'dupa `retry`, nimic: se termina')

    @unittest.skipUnless(hasattr(signal, 'SIGUSR1'), 'fara SIGUSR1 pe aceasta platforma')
    def test_fara_handler_python_nu_se_schimba_nimic(self):
        vechi = signal.signal(signal.SIGUSR1, signal.SIG_DFL)
        self.addCleanup(signal.signal, signal.SIGUSR1, vechi)
        self.assertFalse(asistent._urmareste_oprirea(signal.SIGUSR1))
        self.assertEqual(signal.getsignal(signal.SIGUSR1), signal.SIG_DFL)


# --------------------------------------------------------------------------- carduri (v1.10)

class CarduriV110(Baza):
    """v1.10: brieful viu. `carduri` pe mesajul `brief`; `POST .../fir/<id>/carduri/<card_id>` {raspuns: da|nu, motiv?}."""

    CARDURI = [
        {'id': 'azi', 'titlu': 'Ce te asteapta azi', 'text': 'Doua taskuri cu termen azi.'},
        {'id': 'p1', 'titlu': 'Curat inbox-ul', 'text': 'Sunt 40 de stiri mai vechi de o luna.',
         'propunere': {'actiune': 'curata-inbox', 'descriere': 'Arhivez stirile vechi din inbox'}},
        {'id': 'p2', 'titlu': 'Reiau backup-ul', 'text': 'Backup-ul de noapte a picat.',
         'propunere': {'actiune': 'reia-lucrare', 'descriere': 'Reiau backup-ul de noapte'}},
    ]

    def brief(self, carduri=None, token=FULL, **camp):
        corp = {'tip': 'brief', 'text': '1. Doua taskuri azi', 'titlu': 'Azi', 'carduri': self.CARDURI if carduri is None else carduri}
        corp.update(camp)
        r = self.scrie_asistent(token=token, **corp)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['id']

    def raspunde(self, mid, card, raspuns='da', token=DEVICE, **camp):
        return self.client.post('/api/asistent/fir/%s/carduri/%s' % (mid, card), json=dict({'raspuns': raspuns}, **camp),
                                headers=self.h(token))

    def mesaj(self, id_):
        return next(m for m in self.vedere()['fir'] if m['id'] == id_)

    def test_cardurile_se_stocheaza_si_se_intorc_cu_cheile_fixe(self):
        mid = self.brief()
        m = self.mesaj(mid)
        self.assertEqual([c['id'] for c in m['carduri']], ['azi', 'p1', 'p2'])
        self.assertEqual(m['carduri'][0], {'id': 'azi', 'titlu': 'Ce te asteapta azi', 'text': 'Doua taskuri cu termen azi.',
                                           'propunere': None, 'raspuns': None, 'vazut': None})
        self.assertEqual(m['carduri'][1]['propunere'], {'actiune': 'curata-inbox', 'descriere': 'Arhivez stirile vechi din inbox', 'dovada': None})
        self.assertIsNone(m['card'])
        self.assertIn('carduri', self.vedere()['capabilitati'])

    # ---- v1.27: dovada, „Mâine”, vazut

    DOVADA = {'sursa': 'Inbox', 'text': '40 de stiri mai vechi de o luna'}

    def cu_dovada(self, dovada):
        return [dict(self.CARDURI[1], propunere=dict(self.CARDURI[1]['propunere'], dovada=dovada))]

    def vazut(self, mid, card, token=DEVICE):
        return self.client.post('/api/asistent/fir/%s/carduri/%s/vazut' % (mid, card), json={}, headers=self.h(token))

    def test_dovada_se_stocheaza_pe_propunere_si_propuneri_e_in_capabilitati(self):
        mid = self.brief(self.cu_dovada(dict(self.DOVADA, sursa='  Inbox ')))
        self.assertEqual(self.mesaj(mid)['carduri'][0]['propunere']['dovada'], self.DOVADA)
        self.assertIn('propuneri', self.vedere()['capabilitati'])

    def test_dovada_invalida_da_400_cu_calea(self):
        for nume, dovada, cale in (('fara text', {'sursa': 'Inbox'}, 'propunere.dovada.text'), ('sursa lunga', {'sursa': 'x' * 21, 'text': 'y'}, 'dovada.sursa'),
                                   ('text lung', {'sursa': 'x', 'text': 'y' * 161}, 'dovada.text'), ('camp in plus', dict(self.DOVADA, ref='t1'), 'dovada'),
                                   ('goala', {'sursa': ' ', 'text': 'y'}, 'dovada'), ('nu e obiect', 'Inbox', 'dovada')):
            with self.subTest(nume):
                r = self.scrie_asistent(tip='brief', text='x', carduri=self.cu_dovada(dovada))
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn(cale, r.get_json()['error'])

    def test_maine_pune_raspunsul_pe_card_si_mesajul_in_coada(self):
        mid = self.brief()
        r = self.raspunde(mid, 'p1', 'maine')
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['raspuns']['valoare'], 'maine')
        ion = self.mesaj(r.get_json()['id'])
        self.assertEqual((ion['text'], ion['stare'], ion['card']['raspuns']), ('Mâine: Arhivez stirile vechi din inbox', 'nou', 'maine'))
        self.assertEqual(self.mesaj(mid)['carduri'][1]['raspuns']['valoare'], 'maine')
        self.assertEqual(self.raspunde(mid, 'p1', 'maine').status_code, 200, 'dublu-tap')
        self.assertEqual(self.raspunde(mid, 'p1', 'da').status_code, 409, 'alt raspuns dupa primul')
        self.assertEqual(self.raspunde(mid, 'p2', 'maine', motiv='x').status_code, 400, 'motivul e doar la nu')

    def test_vazut_noteaza_primul_moment_fara_mesaj_in_fir(self):
        mid = self.brief()
        inainte = len(self.vedere()['fir'])
        self.assertIsNone(self.mesaj(mid)['carduri'][1]['vazut'])
        r = self.vazut(mid, 'p1')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        ts = r.get_json()['vazut']
        self.assertEqual(r.get_json(), {'id': mid, 'card': 'p1', 'vazut': ts})
        self.assertEqual(self.mesaj(mid)['carduri'][1]['vazut'], ts)
        self.assertIsNone(self.mesaj(mid)['carduri'][2]['vazut'], 'doar cardul cerut')
        self.assertEqual(self.vazut(mid, 'p1', token=FULL).get_json()['vazut'], ts, 'a doua cerere pastreaza primul moment')
        self.assertEqual(len(self.vedere()['fir']), inainte, 'fara mesaj in fir')
        self.assertEqual(self.raspunde(mid, 'p1', 'da').status_code, 201, 'vazut nu e raspuns')

    def test_vazut_pe_ce_nu_exista_sau_nu_e_propunere(self):
        mid = self.brief()
        self.assertEqual(self.vazut(mid, 'azi').status_code, 409, 'cardul fara propunere')
        self.assertEqual(self.vazut(mid, 'p9').status_code, 404)
        self.assertEqual(self.vazut('m_000000', 'p1').status_code, 404)
        self.assertEqual(self.client.post('/api/asistent/fir/%s/carduri/p1/vazut' % mid, json={}).status_code, 401)

    def test_mesajele_fara_carduri_au_lista_goala(self):
        self.scrie_asistent(tip='brief', text='Brief vechi')
        self.scrie_ion('salut')
        for m in self.vedere()['fir']:
            self.assertEqual((m['carduri'], m['card']), ([], None), m['cine'])

    def test_cardurile_nu_intra_pe_alt_tip_decat_brief(self):
        for tip in ('info', 'raspuns', 'rezultat', 'alerta'):
            with self.subTest(tip=tip):
                r = self.scrie_asistent(tip=tip, carduri=self.CARDURI)
                self.assertEqual(r.status_code, 400)
                self.assertIn('corpul.carduri', r.get_json()['error'])
        self.assertEqual(self.vedere()['fir'], [])

    def test_carduri_null_e_valid_si_nu_scrie_nimic_in_plus(self):
        self.assertEqual(self.scrie_asistent(tip='brief', text='x', carduri=None).status_code, 201)
        self.assertNotIn('carduri', self.randuri('fir.jsonl')[-1])

    def test_carduri_invalide_dau_400_cu_calea_si_nu_scriu_nimic(self):
        card = dict(self.CARDURI[1])
        cazuri = (('lista goala', [], 'corpul.carduri'),
                  ('nu e lista', 'azi', 'corpul.carduri'),
                  ('6 carduri', [dict(card, id='c%d' % i) for i in range(6)], 'corpul.carduri'),
                  ('cardul nu e obiect', ['azi'], 'corpul.carduri[0]'),
                  ('camp necunoscut', [dict(card, culoare='rosu')], 'corpul.carduri[0].culoare'),
                  ('fara id', [{k: v for k, v in card.items() if k != 'id'}], 'corpul.carduri[0].id'),
                  ('id cu spatiu', [dict(card, id='un card')], 'corpul.carduri[0].id'),
                  ('id de 41', [dict(card, id='a' * 41)], 'corpul.carduri[0].id'),
                  ('id duplicat', [card, dict(card)], 'corpul.carduri[1].id'),
                  ('titlu gol', [dict(card, titlu='  ')], 'corpul.carduri[0].titlu'),
                  ('titlu de 81', [dict(card, titlu='t' * 81)], 'corpul.carduri[0].titlu'),
                  ('text lipsa', [{k: v for k, v in card.items() if k != 'text'}], 'corpul.carduri[0].text'),
                  ('text de 401', [dict(card, text='t' * 401)], 'corpul.carduri[0].text'),
                  ('propunere nu e obiect', [dict(card, propunere='da')], 'corpul.carduri[0].propunere'),
                  ('propunere cu camp strain', [dict(card, propunere={'actiune': 'a', 'descriere': 'b', 'x': 1})],
                   'corpul.carduri[0].propunere.x'),
                  ('actiune cu majuscule', [dict(card, propunere={'actiune': 'Curata', 'descriere': 'b'})],
                   'corpul.carduri[0].propunere.actiune'),
                  ('descriere de 201', [dict(card, propunere={'actiune': 'a', 'descriere': 'd' * 201})],
                   'corpul.carduri[0].propunere.descriere'),
                  ('descriere goala', [dict(card, propunere={'actiune': 'a', 'descriere': ' '})],
                   'corpul.carduri[0].propunere.descriere'))
        for nume, carduri, cale in cazuri:
            with self.subTest(nume):
                r = self.scrie_asistent(tip='brief', text='x', carduri=carduri)
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn(cale, r.get_json()['error'])
        self.assertEqual(self.randuri('fir.jsonl'), [])

    def test_limitele_exacte_trec(self):
        card = {'id': 'a' * 40, 'titlu': 't' * 80, 'text': 'x' * 400, 'propunere': {'actiune': 'a' * 40, 'descriere': 'd' * 200}}
        r = self.scrie_asistent(tip='brief', text='x', carduri=[dict(card, id='c%d' % i) for i in range(4)] + [card])
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))

    def test_da_pune_raspunsul_pe_card_si_mesajul_lui_ion_in_coada(self):
        mid = self.brief()
        self.acum += timedelta(seconds=30)
        r = self.raspunde(mid, 'p1')
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        cor = r.get_json()
        ion = self.noi()
        self.assertEqual(len(ion), 1)
        self.assertEqual((ion[0]['id'], ion[0]['cine'], ion[0]['text'], ion[0]['stare'], ion[0]['raspuns_la'], ion[0]['via']),
                         (cor['id'], 'ion', 'Da: Arhivez stirile vechi din inbox', 'nou', mid, 'dispozitiv'))
        self.assertEqual(ion[0]['card'], {'mesaj': mid, 'id': 'p1', 'raspuns': 'da', 'actiune': 'curata-inbox',
                                          'descriere': 'Arhivez stirile vechi din inbox', 'motiv': None})
        card = self.mesaj(mid)['carduri'][1]
        self.assertEqual(card['raspuns'], {'valoare': 'da', 'ts': '2026-11-22T08:00:30Z', 'motiv': None, 'mesaj': cor['id']})
        self.assertEqual(cor['raspuns'], {'valoare': 'da', 'ts': '2026-11-22T08:00:30Z', 'motiv': None})
        self.assertEqual(ion[0]['ts'], card['raspuns']['ts'], 'aceeasi scriere, acelasi moment')
        self.assertIsNone(self.mesaj(mid)['carduri'][2]['raspuns'], 'celelalte carduri raman deschise')

    def test_nu_cu_motiv(self):
        mid = self.brief()
        r = self.raspunde(mid, 'p2', 'nu', motiv='  Il reiau eu, la birou  ')
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        ion = self.noi()[0]
        self.assertEqual(ion['text'], 'Nu: Reiau backup-ul de noapte (Il reiau eu, la birou)')
        self.assertEqual((ion['card']['raspuns'], ion['card']['motiv']), ('nu', 'Il reiau eu, la birou'))
        self.assertEqual(self.mesaj(mid)['carduri'][2]['raspuns']['motiv'], 'Il reiau eu, la birou')

    def test_motiv_null_sau_lipsa_inseamna_fara_motiv_iar_motivul_gol_e_400(self):
        mid = self.brief()
        self.assertEqual(self.raspunde(mid, 'p1', 'nu', motiv=None).status_code, 201)
        self.assertIsNone(self.mesaj(mid)['carduri'][1]['raspuns']['motiv'])
        r = self.raspunde(mid, 'p2', 'nu', motiv='   ')
        self.assertEqual(r.status_code, 400, 'un motiv gol nu se trimite: clientul il omite')
        self.assertIn('corpul.motiv', r.get_json()['error'])

    def test_corpul_invalid_da_400_si_nu_scrie(self):
        mid = self.brief()
        inainte = self.fisier('fir.jsonl')
        cazuri = (('fara raspuns', {}, 'corpul.raspuns'), ('raspuns strain', {'raspuns': 'poate'}, 'corpul.raspuns'),
                  ('camp strain', {'raspuns': 'da', 'x': 1}, 'corpul.x'), ('motiv la da', {'raspuns': 'da', 'motiv': 'fiindca'}, 'corpul.motiv'),
                  ('motiv de 201', {'raspuns': 'nu', 'motiv': 'm' * 201}, 'corpul.motiv'), ('motiv nu e text', {'raspuns': 'nu', 'motiv': 3}, 'corpul.motiv'))
        for nume, corp, cale in cazuri:
            with self.subTest(nume):
                r = self.client.post('/api/asistent/fir/%s/carduri/p1' % mid, json=corp, headers=self.h(DEVICE))
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn(cale, r.get_json()['error'])
        self.assertEqual(self.fisier('fir.jsonl'), inainte)

    def test_acelasi_raspuns_a_doua_oara_e_200_fara_scriere(self):
        mid = self.brief()
        prim = self.raspunde(mid, 'p1').get_json()
        inainte = self.fisier('fir.jsonl')
        r = self.raspunde(mid, 'p1')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json(), dict(prim, repetat=True))
        self.assertEqual(self.fisier('fir.jsonl'), inainte)
        self.assertEqual(len(self.noi()), 1, 'un singur mesaj al lui Ion')

    def test_alt_raspuns_dupa_primul_e_409(self):
        mid = self.brief()
        self.assertEqual(self.raspunde(mid, 'p1', 'nu').status_code, 201)
        inainte = self.fisier('fir.jsonl')
        r = self.raspunde(mid, 'p1', 'da')
        self.assertEqual(r.status_code, 409, r.get_data(as_text=True))
        self.assertEqual(self.fisier('fir.jsonl'), inainte)

    def test_cardul_fara_propunere_da_409(self):
        mid = self.brief()
        inainte = self.fisier('fir.jsonl')
        self.assertEqual(self.raspunde(mid, 'azi').status_code, 409)
        self.assertEqual(self.fisier('fir.jsonl'), inainte)

    def test_necunoscut_da_404(self):
        mid = self.brief()
        ion = self.scrie_ion('un mesaj').get_json()['id']
        info = self.scrie_asistent(tip='info').get_json()['id']
        for nume, id_, card in (('card', mid, 'zzz'), ('mesaj', 'm_ffffff', 'p1'), ('mesajul lui Ion', ion, 'p1'),
                                ('mesaj fara carduri', info, 'p1'), ('id de mesaj invalid', 'x', 'p1'), ('card invalid', mid, 'a%20b')):
            with self.subTest(nume):
                self.assertEqual(self.raspunde(id_, card).status_code, 404)

    def test_fara_token_401_si_sesiune_cu_csrf(self):
        mid = self.brief()
        self.assertEqual(self.raspunde(mid, 'p1', token=None).status_code, 401)
        self.login()
        self.client.get('/api/asistent')
        csrf = {'X-CSRF-Token': self.client.get_cookie('csrf_token').value}
        r = self.client.post('/api/asistent/fir/%s/carduri/p1' % mid, json={'raspuns': 'da'}, headers=csrf)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual(self.noi()[0]['via'], 'sesiune')

    def test_tokenul_de_masina_raspunde_si_el(self):
        mid = self.brief()
        r = self.raspunde(mid, 'p1', token=FULL)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual(self.noi()[0]['via'], 'masina')

    def test_raspunsul_la_card_nu_intra_in_cele_30_de_mesaje_pe_ora(self):
        mid = self.brief()
        for i in range(30):
            self.assertEqual(self.scrie_ion('mesaj %d' % i).status_code, 201)
        self.assertEqual(self.scrie_ion('al 31-lea').status_code, 429)
        self.assertEqual(self.raspunde(mid, 'p1').status_code, 201, 'cardul nu se blocheaza dupa o rafala de mesaje')

    def test_raspunsul_misca_rev_si_apare_in_delta(self):
        mid = self.brief()
        rev = self.vedere()['fir_rev']
        self.assertEqual(self.raspunde(mid, 'p1').status_code, 201)
        r = self.client.get('/api/asistent', query_string={'dupa': rev}, headers=self.h(DEVICE))
        corp = r.get_json()
        self.assertTrue(corp['fir_delta'])
        self.assertEqual([m['id'] for m in corp['fir']][0], mid, 'brieful s-a schimbat (raspuns pe card): vine in delta')
        self.assertEqual(len(corp['fir']), 2, 'brieful si mesajul lui Ion')

    def test_brieful_cu_raspuns_nu_cade_la_plafonul_de_500(self):
        mid = self.brief()
        self.raspunde(mid, 'p1')
        randuri = self.randuri('fir.jsonl')
        for i in range(520):
            randuri.append({'id': 'm_%06x' % (0x100000 + i), 'ts': '2026-11-22T07:00:00Z', 'cine': 'asistent', 'tip': 'info', 'text': 'x',
                            'stare': None, 'loc': 'chat'})
        self.scrie_randuri('fir.jsonl', randuri)
        self.assertEqual(self.scrie_ion('ultimul').status_code, 201)
        self.assertEqual(len(self.randuri('fir.jsonl')), 500)

    def test_alte_campuri_ale_brieful_raman_ca_inainte(self):
        mid = self.brief(butoane=['deschide'], push={'prioritate': 'silent'})
        m = self.mesaj(mid)
        self.assertEqual((m['tip'], m['titlu'], m['butoane'], m['text']), ('brief', 'Azi', ['deschide'], '1. Doua taskuri azi'))



class TestOreDeLiniste(unittest.TestCase):
    """Principiul 8 din decizia 2026-12-05-torq-definitiv: noaptea, `normal` pleaca `silent`; `urgent` ramane."""

    def ora(self, h, m=0):
        return datetime(2026, 12, 5, h, m, tzinfo=asistent.FUS_ION)

    def test_noaptea_normal_devine_silent(self):
        with mock.patch.dict(os.environ, {'ASISTENT_LINISTE': '22:00-07:30'}):
            for h, m in ((22, 0), (23, 59), (0, 0), (3, 15), (7, 29)):
                self.assertEqual(asistent.prioritate_cu_liniste('normal', self.ora(h, m)), 'silent', (h, m))
            for h, m in ((7, 30), (12, 0), (21, 59)):
                self.assertEqual(asistent.prioritate_cu_liniste('normal', self.ora(h, m)), 'normal', (h, m))

    def test_urgent_si_silent_raman(self):
        with mock.patch.dict(os.environ, {'ASISTENT_LINISTE': '22:00-07:30'}):
            self.assertEqual(asistent.prioritate_cu_liniste('urgent', self.ora(3)), 'urgent')
            self.assertEqual(asistent.prioritate_cu_liniste('silent', self.ora(12)), 'silent')

    def test_ora_lui_ion_nu_utc(self):
        with mock.patch.dict(os.environ, {'ASISTENT_LINISTE': '22:00-07:30'}):
            utc = datetime(2026, 12, 5, 20, 30, tzinfo=timezone.utc)        # 22:30 la Bucuresti (EET, UTC+2)
            self.assertEqual(asistent.prioritate_cu_liniste('normal', utc), 'silent')

    def test_interval_in_aceeasi_zi_si_dezactivat(self):
        with mock.patch.dict(os.environ, {'ASISTENT_LINISTE': '13:00-14:00'}):
            self.assertEqual(asistent.prioritate_cu_liniste('normal', self.ora(13, 30)), 'silent')
            self.assertEqual(asistent.prioritate_cu_liniste('normal', self.ora(14, 0)), 'normal')
        for v in ('', 'oricand', '25:00-07:00', '08:00-08:00'):
            with mock.patch.dict(os.environ, {'ASISTENT_LINISTE': v}):
                self.assertEqual(asistent.prioritate_cu_liniste('normal', self.ora(3)), 'normal', v)


class SetariV116(Baza):
    """v1.16: `GET`/`PUT /api/asistent/setari` (reguli, ore de liniste) si cititorul lor din `prioritate_cu_liniste`."""

    def setari(self, token=FULL):
        return self.client.get('/api/asistent/setari', headers=self.h(token))

    def pune(self, corp, token=FULL):
        return self.client.put('/api/asistent/setari', json=corp, headers=self.h(token))

    def setUp(self):
        super().setUp()
        from database import get_db
        conn = get_db()
        conn.execute("DELETE FROM app_settings WHERE key IN ('asistent_reguli', 'asistent_liniste')")
        conn.commit()
        conn.close()
        self.addCleanup(self._curata)

    def _curata(self):
        from database import get_db
        conn = get_db()
        conn.execute("DELETE FROM app_settings WHERE key IN ('asistent_reguli', 'asistent_liniste')")
        conn.commit()
        conn.close()

    def test_implicit_intreaba_si_liniste_din_mediu(self):
        os.environ['ASISTENT_LINISTE'] = '21:00-06:00'
        self.assertEqual(self.setari().get_json(), {'reguli': 'intreaba', 'liniste': '21:00-06:00'})
        os.environ.pop('ASISTENT_LINISTE')
        self.assertEqual(self.setari().get_json(), {'reguli': 'intreaba', 'liniste': '22:00-07:30'})
        os.environ['ASISTENT_LINISTE'] = ''
        self.assertEqual(self.setari().get_json()['liniste'], '')

    def test_put_pe_rand_pastreaza_ce_lipseste_si_raspunde_cu_starea_intreaga(self):
        r = self.pune({'reguli': 'lasa'})
        self.assertEqual((r.status_code, r.get_json()), (200, {'reguli': 'lasa', 'liniste': ''}))   # mediul din setUp e ''
        r = self.pune({'liniste': '23:00-06:30'})
        self.assertEqual((r.status_code, r.get_json()), (200, {'reguli': 'lasa', 'liniste': '23:00-06:30'}))
        self.assertEqual(self.setari().get_json(), {'reguli': 'lasa', 'liniste': '23:00-06:30'})
        r = self.pune({'reguli': 'niciodata', 'liniste': ''})
        self.assertEqual(r.get_json(), {'reguli': 'niciodata', 'liniste': ''})

    def test_valori_gresite_dau_400_si_nu_schimba_nimic(self):
        self.pune({'reguli': 'fara'})
        for corp in ({}, {'reguli': 'poate'}, {'reguli': None}, {'liniste': '8:00'}, {'liniste': '08:00-08:00'}, {'liniste': '24:00-07:00'},
                     {'liniste': '22:00-07:75'}, {'liniste': 5}, {'reguli': 'lasa', 'altceva': 1}, []):
            with self.subTest(corp=corp):
                self.assertEqual(self.pune(corp).status_code, 400)
        self.assertEqual(self.setari().get_json()['reguli'], 'fara')

    def test_un_pas_cu_liniste_gresita_nu_scrie_nici_regula(self):
        self.assertEqual(self.pune({'reguli': 'lasa', 'liniste': 'oricand'}).status_code, 400)
        self.assertEqual(self.setari().get_json()['reguli'], 'intreaba')

    def test_fara_autentificare_401_dispozitivul_poate(self):
        self.assertEqual(self.client.get('/api/asistent/setari').status_code, 401)
        self.assertEqual(self.client.put('/api/asistent/setari', json={'reguli': 'lasa'}).status_code, 401)
        self.assertEqual(self.pune({'reguli': 'lasa'}, DEVICE).status_code, 200)
        self.assertEqual(self.setari(DEVICE).get_json()['reguli'], 'lasa')

    def test_valoarea_stocata_bate_mediul_in_prioritate_cu_liniste(self):
        noaptea = datetime(2026, 12, 5, 3, 0, tzinfo=asistent.FUS_ION)
        self.assertEqual(asistent.prioritate_cu_liniste('normal', noaptea), 'normal')          # mediul '' = oprit
        self.pune({'liniste': '01:00-05:00'})
        self.assertEqual(asistent.prioritate_cu_liniste('normal', noaptea), 'silent')
        self.assertEqual(asistent.prioritate_cu_liniste('urgent', noaptea), 'urgent')
        os.environ['ASISTENT_LINISTE'] = '22:00-07:30'
        self.pune({'liniste': ''})                                                             # oprit explicit de Ion bate mediul
        self.assertEqual(asistent.prioritate_cu_liniste('normal', noaptea), 'normal')

    def test_capabilitatea_setari(self):
        self.assertIn('setari', self.vedere()['capabilitati'])


class PasiLucruV117(Baza):
    """v1.17: `pasi` si `pasi_total` pe mesajul `lucreaza`, pastrati la editarea pe loc."""

    PASI = [{'unealta': 'lucru', 'eticheta': 'Caut pe eMAG'}, {'unealta': 'lucru', 'eticheta': 'Compar preturile'}]

    def lucreaza(self, **camp):
        r = self.scrie_asistent(tip='lucreaza', text='Caut', **camp)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['id']

    def mesaj(self, id_):
        return next(m for m in self.vedere()['fir'] if m['id'] == id_)

    def edit(self, id_, corp):
        return self.client.put('/api/asistent/fir/%s' % id_, json=corp, headers=self.h(FULL))

    def test_lucreaza_poarta_pasi_si_pasi_total(self):
        id_ = self.lucreaza(pasi=self.PASI, pasi_total=5)
        m = self.mesaj(id_)
        self.assertEqual((m['pasi'], m['pasi_total']), (self.PASI, 5))

    def test_fara_ele_pasi_goala_si_pasi_total_null(self):
        m = self.mesaj(self.lucreaza())
        self.assertEqual((m['pasi'], m.get('pasi_total', 'lipsa')), ([], 'lipsa'))

    def test_pasi_total_doar_la_lucreaza_si_durata_nu_la_lucreaza(self):
        self.assertEqual(self.scrie_asistent(tip='raspuns', pasi_total=3).status_code, 400)
        self.assertEqual(self.scrie_asistent(tip='lucreaza', text='x', durata_s=3).status_code, 400)
        for v in (0, -1, 1.5, True, '3', 1001):
            with self.subTest(v=v):
                self.assertEqual(self.scrie_asistent(tip='lucreaza', text='x', pasi_total=v).status_code, 400)

    def test_peste_30_de_pasi_400(self):
        self.assertEqual(self.scrie_asistent(tip='lucreaza', text='x', pasi=self.PASI * 16).status_code, 400)

    def test_editarea_pe_loc_pastreaza_pasii_cand_lipsesc_si_ii_inlocuieste_cand_vin(self):
        id_ = self.lucreaza(pasi=self.PASI[:1], pasi_total=4)
        self.assertEqual(self.edit(id_, {'text': 'Compar'}).status_code, 200)
        m = self.mesaj(id_)
        self.assertEqual((m['text'], m['pasi'], m['pasi_total']), ('Compar', self.PASI[:1], 4))
        self.assertEqual(self.edit(id_, {'text': 'Compar', 'pasi': self.PASI}).status_code, 200)
        self.assertEqual(self.mesaj(id_)['pasi'], self.PASI)
        self.assertEqual(self.edit(id_, {'text': 'Compar', 'pasi_total': None}).status_code, 200)
        self.assertNotIn('pasi_total', self.mesaj(id_))
        self.assertEqual(self.edit(id_, {'text': 'Compar', 'pasi': []}).status_code, 200)
        self.assertEqual(self.mesaj(id_)['pasi'], [])

    def test_aceleasi_valori_nu_rescriu_firul(self):
        id_ = self.lucreaza(pasi=self.PASI, pasi_total=5)
        self.assertEqual(self.edit(id_, {'text': 'Caut', 'pasi': self.PASI, 'pasi_total': 5}).get_json()['actualizat'], None)
        self.assertIsNotNone(self.edit(id_, {'text': 'Caut', 'pasi_total': 6}).get_json()['actualizat'])

    def test_editarea_cu_pasi_invalizi_400(self):
        id_ = self.lucreaza()
        self.assertEqual(self.edit(id_, {'text': 'a', 'pasi': [{'unealta': 'x'}]}).status_code, 400)
        self.assertEqual(self.edit(id_, {'text': 'a', 'pasi_total': 0}).status_code, 400)


# --------------------------------------------------------------------------- v1.24: sursele raspunsului (V-T)

class SurseV124(Baza):
    """Mesajul `raspuns|info|rezultat` al asistentului poarta `surse`: nota, codul si manualul pe care Torq s-a bazat, ca Torqa sa le arate ca pastile.
    Aditiv: lipsa lui da `[]`, un Torqa vechi ignora cheia, nu exista schema noua."""

    NOTA = {'tip': 'nota', 'id': 'wiki/job/abb-acs880/commissioning.md', 'titlu': 'ACS880 commissioning', 'linie': 12}
    COD = {'tip': 'cod', 'id': 'wiki/job/abb-acs880/fault-codes.md', 'titlu': 'F30001 · Overcurrent', 'cod': 'F30001', 'linie': 145, 'familie': 'abb-acs880'}
    MANUAL = {'tip': 'manual', 'id': 'raw/abb-acs880/fw-sw-manuals/ACS880_Firmware.pdf', 'titlu': 'ACS880 Firmware manual', 'pagina': 311,
              'familie': 'abb-acs880'}

    @staticmethod
    def intoarse(s):
        return {'tip': s['tip'], 'id': s['id'], 'titlu': s['titlu'], 'pagina': s.get('pagina'), 'linie': s.get('linie'),
                'familie': s.get('familie'), 'cod': s.get('cod')}

    def test_sursele_se_intorc_in_ordine_cu_toate_cheile(self):
        r = self.scrie_asistent(tip='raspuns', surse=[self.MANUAL, self.NOTA, self.COD])
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        for token in (FULL, DEVICE):
            self.assertEqual(self.vedere(token)['fir'][0]['surse'], [self.intoarse(s) for s in (self.MANUAL, self.NOTA, self.COD)])
        self.assertEqual(set(self.vedere()['fir'][0]['surse'][0]), {'tip', 'id', 'titlu', 'pagina', 'linie', 'familie', 'cod'})

    def test_delta_si_filtrul_pe_loc_dau_aceleasi_surse(self):
        self.scrie_asistent(tip='info', text='intai')
        self.scrie_asistent(tip='raspuns', text='apoi', surse=[self.NOTA])
        v = self.vedere()
        delta = self.client.get('/api/asistent?dupa=%d&loc=chat' % (v['fir_rev'] - 1), headers=self.h(DEVICE)).get_json()
        self.assertTrue(delta['fir_delta'])
        self.assertEqual([(m['text'], m['surse']) for m in delta['fir']], [('apoi', [self.intoarse(self.NOTA)])])

    def test_fara_surse_lista_e_goala_la_orice_mesaj(self):
        self.assertEqual(self.scrie_asistent(tip='raspuns').status_code, 201)
        self.assertEqual(self.scrie_asistent(tip='raspuns', surse=None).status_code, 201)
        self.assertEqual(self.scrie_asistent(tip='raspuns', surse=[]).status_code, 201, 'lista goala e valida: un raspuns fara surse')
        self.assertEqual(self.scrie_ion('Salut').status_code, 201)
        self.assertEqual(self.scrie_asistent(tip='alerta').status_code, 201)
        self.assertEqual([m['surse'] for m in self.vedere()['fir']], [[]] * 5)

    def test_mesajele_vechi_fara_camp_dau_lista_goala(self):
        self.scrie_randuri('fir.jsonl', [{'id': 'm_0000a1', 'ts': '2026-11-20T10:00:00Z', 'cine': 'asistent', 'tip': 'raspuns', 'text': 'vechi'}])
        self.assertEqual(self.vedere()['fir'][0]['surse'], [])

    def test_capabilitatea_se_anunta(self):
        for token in (FULL, DEVICE):
            self.assertIn('surse', self.vedere(token)['capabilitati'])

    def test_doar_raspuns_info_si_rezultat(self):
        for tip in ('raspuns', 'info', 'rezultat'):
            with self.subTest(tip=tip):
                self.assertEqual(self.scrie_asistent(tip=tip, surse=[self.NOTA]).status_code, 201)
        for tip in ('brief', 'alerta', 'lucreaza'):
            with self.subTest(tip=tip):
                r = self.scrie_asistent(tip=tip, surse=[self.NOTA])
                self.assertEqual(r.status_code, 400)
                self.assertIn('corpul.surse', r.get_json()['error'])
        r = self.scrie_asistent(tip='intrebare', optiuni=OPTIUNI, surse=[self.NOTA])
        self.assertEqual(r.status_code, 400)

    def test_mesajul_lui_ion_nu_poarta_surse(self):
        for token in (DEVICE, FULL):
            self.assertEqual(self.scrie_ion('Salut', token=token, surse=[self.NOTA]).status_code, 400)

    def test_validarea_fiecarei_surse_da_400_cu_calea_campului(self):
        def cu(**schimbari):
            s = dict(self.NOTA)
            s.update(schimbari)
            return s
        rele = (
            ('corpul.surse[0].tip', cu(tip='pagina')), ('corpul.surse[0].tip', cu(tip=None)),
            ('corpul.surse[0].id', cu(id='')), ('corpul.surse[0].id', cu(id=5)), ('corpul.surse[0].id', cu(id='../scapa.md')),
            ('corpul.surse[0].id', cu(id='/etc/x.md')), ('corpul.surse[0].id', cu(id='C:/x.md')), ('corpul.surse[0].id', cu(id='wiki/.ascuns/x.md')),
            ('corpul.surse[0].id', cu(id='wiki/a\nb.md')), ('corpul.surse[0].id', cu(id='wiki/job/x.pdf')), ('corpul.surse[0].id', cu(id='a' * 400 + '.md')),
            ('corpul.surse[0].titlu', cu(titlu='')), ('corpul.surse[0].titlu', cu(titlu='   ')), ('corpul.surse[0].titlu', cu(titlu='x' * 141)),
            ('corpul.surse[0].titlu', cu(titlu='a\nb')), ('corpul.surse[0].titlu', cu(titlu=7)),
            ('corpul.surse[0].linie', cu(linie=0)), ('corpul.surse[0].linie', cu(linie=10 ** 7 + 1)), ('corpul.surse[0].linie', cu(linie='3')),
            ('corpul.surse[0].linie', cu(linie=True)),
            ('corpul.surse[0].pagina', cu(pagina=3)), ('corpul.surse[0].cod', cu(cod='F1')),
            ('corpul.surse[0].familie', cu(familie='Mare')), ('corpul.surse[0].familie', cu(familie='../x')),
            ('corpul.surse[0].extra', cu(extra=1)),
            ('corpul.surse[0].id', dict(self.MANUAL, id='raw/a/b.docx')),
            ('corpul.surse[0].pagina', dict(self.MANUAL, pagina=0)), ('corpul.surse[0].pagina', dict(self.MANUAL, pagina=100001)),
            ('corpul.surse[0].linie', dict(self.MANUAL, linie=3)),
            ('corpul.surse[0].cod', dict(self.COD, cod=None)), ('corpul.surse[0].cod', dict(self.COD, cod='  ')),
            ('corpul.surse[0].cod', dict(self.COD, cod='x' * 41)), ('corpul.surse[0].pagina', dict(self.COD, pagina=4)),
        )
        for cale, surse in rele:
            with self.subTest(cale=cale, surse=surse):
                r = self.scrie_asistent(tip='raspuns', surse=[surse])
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn(cale, r.get_json()['error'])
        for cale, surse in (('corpul.surse', 'nota'), ('corpul.surse', {}), ('corpul.surse[0]', ['x']), ('corpul.surse[0]', [None]), ('corpul.surse[0]', [[]])):
            with self.subTest(cale=cale, surse=surse):
                r = self.scrie_asistent(tip='raspuns', surse=surse)
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn(cale, r.get_json()['error'])
        self.assertEqual(self.vedere()['fir'], [], 'un corp respins nu scrie nimic')

    def test_cel_mult_20_de_surse(self):
        surse = [dict(self.NOTA, id='wiki/job/n%d.md' % i) for i in range(21)]
        r = self.scrie_asistent(tip='raspuns', surse=surse)
        self.assertEqual(r.status_code, 400)
        self.assertIn('corpul.surse', r.get_json()['error'])
        self.assertEqual(self.scrie_asistent(tip='raspuns', surse=surse[:20]).status_code, 201)
        self.assertEqual(len(self.vedere()['fir'][0]['surse']), 20)

    def test_calea_se_normalizeaza_si_dublurile_se_strang_in_ordine(self):
        r = self.scrie_asistent(tip='raspuns', surse=[
            dict(self.NOTA, id='wiki//job\\abb-acs880/commissioning.md'),
            dict(self.MANUAL, pagina=3), dict(self.MANUAL, pagina=4),
            dict(self.NOTA, titlu='alt titlu, aceeasi nota'),
            dict(self.COD), dict(self.COD, linie=146)])
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        surse = self.vedere()['fir'][0]['surse']
        self.assertEqual([(s['tip'], s['id'], s['pagina'], s['linie'], s['cod']) for s in surse], [
            ('nota', 'wiki/job/abb-acs880/commissioning.md', None, 12, None),
            ('manual', self.MANUAL['id'], 3, None, None), ('manual', self.MANUAL['id'], 4, None, None),
            ('cod', self.COD['id'], None, 145, 'F30001'), ('cod', self.COD['id'], None, 146, 'F30001')],
            'aceeasi pagina a aceluiasi manual o data; alta pagina ramane; prima aparitie a unei note bate titlul celei de a doua')
        self.assertEqual(surse[0]['titlu'], 'ACS880 commissioning')

    def test_sursa_nu_cere_ca_fisierul_sa_existe_in_oglinda(self):
        r = self.scrie_asistent(tip='raspuns', surse=[dict(self.NOTA, id='wiki/job/nota-scrisa-azi-pe-laptop.md')])
        self.assertEqual(r.status_code, 201, 'oglinda serverului poate fi in urma: raspunsul nu se pierde pentru o pastila')

    def test_titlul_si_codul_se_strang_de_spatii(self):
        self.scrie_asistent(tip='raspuns', surse=[dict(self.COD, titlu='  F30001  ', cod=' F30001 ')])
        s = self.vedere()['fir'][0]['surse'][0]
        self.assertEqual((s['titlu'], s['cod']), ('F30001', 'F30001'))

    def test_fara_token_401_si_dispozitivul_nu_scrie_ca_asistent(self):
        corp = {'cine': 'asistent', 'tip': 'raspuns', 'text': 'x', 'surse': [self.NOTA]}
        self.assertEqual(self.client.post('/api/asistent/fir', json=corp).status_code, 401)
        self.assertEqual(self.client.post('/api/asistent/fir', json=corp, headers=self.h(DEVICE)).status_code, 403)
        self.assertEqual(self.vedere()['fir'], [])

    def test_raspunsul_la_o_cerere_de_rezumat_pastreaza_sursele_si_textul(self):
        r = self.scrie_asistent(tip='raspuns', text='Rezumat', surse=[self.NOTA], sugestii=['Da'], pasi=[{'unealta': 'vault', 'eticheta': 'Citit nota'}])
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        m = self.vedere()['fir'][0]
        self.assertEqual((m['text'], m['sugestii'], len(m['pasi']), len(m['surse'])), ('Rezumat', ['Da'], 1, 1), 'sursele nu strica celelalte campuri')


class UrmeV125(Baza):
    """`GET /api/asistent/urme`: ce a intrebat Ion despre un obiect si ce a raspuns Torq, cautat in tot firul (nu doar in cele 100 din vedere)."""

    TASK = {'tip': 'task', 'id': 'task-7', 'titlu': 'Verifica STO'}

    def urme(self, token=DEVICE, **params):
        return self.client.get('/api/asistent/urme', query_string=params, headers=self.h(token))

    def intreaba(self, text='Ce inseamna?', ref=None, token=DEVICE):
        r = self.scrie_ion(text, token=token, ref=ref or self.TASK)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.acum += timedelta(minutes=2)
        return r.get_json()['id']

    def raspunde(self, id_, tip='raspuns', text='Raspuns', **camp):
        r = self.scrie_asistent(tip=tip, text=text, raspuns_la=id_, **camp)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.acum += timedelta(minutes=1)
        return r.get_json()['id']

    def ok(self, **params):
        r = self.urme(**params)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def test_o_intrebare_cu_raspunsul_ei(self):
        q = self.intreaba('Ce inseamna STO aici?')
        a = self.raspunde(q, text='STO taie cuplul.\nSUGESTII: Da | Nu', titlu='STO')
        v = self.ok(tip='task', id='task-7')
        self.assertEqual((v['tip'], v['id'], v['total']), ('task', 'task-7', 1))
        self.assertEqual(len(v['urme']), 1)
        u = v['urme'][0]
        self.assertEqual((u['id'], u['text'], u['lucreaza']), (q, 'Ce inseamna STO aici?', False))
        self.assertEqual(u['ts'], '2026-11-22T08:00:00Z')
        self.assertEqual(u['raspuns'], {'id': a, 'ts': '2026-11-22T08:02:00Z', 'tip': 'raspuns', 'text': 'STO taie cuplul.', 'titlu': 'STO'})
        self.assertNotIn('citat', u)
        self.assertNotIn('pagina', u)

    def test_cu_sesiune_sau_cu_tokenul_de_masina_la_fel(self):
        self.intreaba()
        self.assertEqual(self.ok(token=FULL, tip='task', id='task-7')['total'], 1)
        self.assertEqual(self.ok(token=DEVICE, tip='task', id='task-7')['total'], 1)

    def test_doua_intrebari_ordine_total_si_limita(self):
        ids = [self.intreaba('Intrebarea %d' % i) for i in range(3)]
        self.intreaba('Alt obiect', ref={'tip': 'task', 'id': 'task-8', 'titlu': 'Alt task'})
        self.raspunde(ids[0], text='r0')
        v = self.ok(tip='task', id='task-7')
        self.assertEqual((v['total'], [u['id'] for u in v['urme']]), (3, ids[::-1]), 'cea mai noua intai')
        v = self.ok(tip='task', id='task-7', limita='2')
        self.assertEqual((v['total'], [u['id'] for u in v['urme']]), (3, [ids[2], ids[1]]), 'total ramane pe tot firul')
        self.assertEqual(self.ok(tip='task', id='task-7', limita='20')['total'], 3)
        v = self.ok(tip='task', id='task-7')
        self.assertEqual([u['raspuns'] and u['raspuns']['text'] for u in v['urme']], [None, None, 'r0'])

    def test_limita_implicita_e_5(self):
        for i in range(7):
            self.intreaba('q%d' % i)
            self.acum += timedelta(minutes=3)
        v = self.ok(tip='task', id='task-7')
        self.assertEqual((v['total'], len(v['urme'])), (7, 5))

    def test_stirile_editiei_se_deosebesc_dupa_titlu(self):
        a = {'tip': 'stiri', 'id': '42', 'titlu': 'Stirea A'}
        b = {'tip': 'stiri', 'id': '42', 'titlu': 'Stirea B', 'citat': 'un fragment selectat'}
        qa, qb1, qb2 = self.intreaba('despre A', ref=a), self.intreaba('despre B', ref=b), self.intreaba('iar B', ref=b)
        v = self.ok(tip='stiri', id='42', titlu='Stirea B')
        self.assertEqual((v['total'], [u['id'] for u in v['urme']]), (2, [qb2, qb1]))
        self.assertEqual(v['urme'][0]['citat'], 'un fragment selectat')
        v = self.ok(tip='stiri', id='42', titlu='Stirea A')
        self.assertEqual((v['total'], [u['id'] for u in v['urme']]), (1, [qa]))
        self.assertNotIn('citat', v['urme'][0])
        self.assertEqual(self.ok(tip='stiri', id='42')['total'], 3, 'fara titlu: toate stirile cu acel id')
        self.assertEqual(self.ok(tip='stiri', id='42', titlu='stirea a')['total'], 0, 'titlul se potriveste exact')

    def test_nota_de_vault_poarta_pagina(self):
        vault, _ = vault_de_proba(self.dir_temp())
        from utils import set_app_setting
        set_app_setting('obsidian_vault_path', vault)
        reseteaza_lista()
        self.addCleanup(reseteaza_lista)
        q = self.intreaba('Ce scrie aici?', ref={'tip': 'vault', 'id': 'raw/manual.pdf', 'titlu': 'Manual p. 9', 'pagina': 9})
        v = self.ok(tip='vault', id='raw/manual.pdf')
        self.assertEqual((v['total'], v['urme'][0]['id'], v['urme'][0]['pagina']), (1, q, 9))

    def test_intrebare_in_lucru_cu_linie_lucreaza(self):
        q = self.intreaba()
        self.assertEqual(self.stare(q, 'preluat').status_code, 200)
        self.raspunde(q, tip='lucreaza', text='Caut in manual')
        u = self.ok(tip='task', id='task-7')['urme'][0]
        self.assertEqual((u['raspuns'], u['lucreaza']), (None, True), 'o linie `lucreaza` nu e raspuns')

    def test_intrebare_preluata_dar_fara_linie_tot_in_lucru(self):
        q = self.intreaba()
        self.stare(q, 'preluat')
        self.assertTrue(self.ok(tip='task', id='task-7')['urme'][0]['lucreaza'])

    def test_lucreaza_cade_la_raspuns_rezultat_si_la_sfarsitul_fara_raspuns(self):
        q1, q2, q3 = self.intreaba('1'), self.intreaba('2'), self.intreaba('3')
        for q in (q1, q2, q3):
            self.stare(q, 'preluat')
            self.raspunde(q, tip='lucreaza', text='lucrez')
        self.raspunde(q1, tip='rezultat', text='Gata: am gasit')
        self.stare(q1, 'gata')
        self.stare(q3, 'eroare')
        u = {x['id']: x for x in self.ok(tip='task', id='task-7')['urme']}
        self.assertEqual((u[q1]['raspuns']['tip'], u[q1]['raspuns']['text'], u[q1]['lucreaza']), ('rezultat', 'Gata: am gasit', False))
        self.assertEqual((u[q2]['raspuns'], u[q2]['lucreaza']), (None, True))
        self.assertEqual((u[q3]['raspuns'], u[q3]['lucreaza']), (None, False), 'a esuat fara raspuns: nu mai e in lucru')

    def test_ultimul_raspuns_bate_cel_dinainte(self):
        q = self.intreaba()
        self.raspunde(q, text='primul')
        self.raspunde(q, tip='rezultat', text='al doilea')
        self.raspunde(q, tip='info', text='o linie de sistem')
        self.raspunde(q, tip='lucreaza', text='iar lucrez')
        r = self.ok(tip='task', id='task-7')['urme'][0]['raspuns']
        self.assertEqual((r['tip'], r['text']), ('rezultat', 'al doilea'))

    def test_intrebare_noua_fara_nimic_nu_e_in_lucru(self):
        self.intreaba()
        u = self.ok(tip='task', id='task-7')['urme'][0]
        self.assertEqual((u['raspuns'], u['lucreaza']), (None, False))

    def test_fara_nicio_intrebare_lista_goala(self):
        self.assertEqual(self.ok(tip='task', id='nu-exista'), {'tip': 'task', 'id': 'nu-exista', 'total': 0, 'urme': []})

    def test_numai_mesajele_lui_ion_sunt_intrebari(self):
        self.assertEqual(self.scrie_asistent(tip='info', ref=self.TASK).status_code, 201)
        self.assertEqual(self.ok(tip='task', id='task-7')['total'], 0)

    def test_intrebarea_din_alt_loc_si_veche_se_gaseste(self):
        """O intrebare din afara celor 100 din vedere, cu `loc` altul decat chatul."""
        q = self.intreaba('veche', ref={'tip': 'stiri-articol', 'id': '9', 'titlu': 'Articol'})
        self.raspunde(q, text='r veche')
        for i in range(105):
            self.scrie_asistent(tip='info', text='zgomot %d' % i, loc='activitate')
        self.assertNotIn(q, [m['id'] for m in self.vedere()['fir']])
        v = self.ok(tip='stiri-articol', id='9')
        self.assertEqual((v['total'], v['urme'][0]['id'], v['urme'][0]['raspuns']['text']), (1, q, 'r veche'))

    def test_textele_se_taie_la_300(self):
        q = self.intreaba('i' * 1000)
        self.raspunde(q, text='r' * 1500)
        u = self.ok(tip='task', id='task-7')['urme'][0]
        self.assertEqual((len(u['text']), len(u['raspuns']['text'])), (300, 300))

    def test_raspunsul_la_alta_intrebare_nu_se_amesteca(self):
        q1, q2 = self.intreaba('1'), self.intreaba('2')
        self.raspunde(q2, text='doar pentru 2')
        u = {x['id']: x for x in self.ok(tip='task', id='task-7')['urme']}
        self.assertIsNone(u[q1]['raspuns'])
        self.assertEqual(u[q2]['raspuns']['text'], 'doar pentru 2')

    def test_cheile_exacte_ale_unei_intrari(self):
        q = self.intreaba()
        self.raspunde(q)
        u = self.ok(tip='task', id='task-7')['urme'][0]
        self.assertEqual(set(u), {'id', 'ts', 'text', 'raspuns', 'lucreaza'})
        self.assertEqual(set(u['raspuns']), {'id', 'ts', 'tip', 'text'})

    def test_400_cu_forma_casei(self):
        rele = [
            ({}, 'tip'),
            ({'id': 'x'}, 'tip'),
            ({'tip': 'necunoscut', 'id': 'x'}, 'tip'),
            ({'tip': 'task'}, 'id'),
            ({'tip': 'task', 'id': ''}, 'id'),
            ({'tip': 'task', 'id': 'x' * 161}, 'id'),
            ({'tip': 'vault', 'id': 'x' * 401}, 'id'),
            ({'tip': 'task', 'id': 'a\x01b'}, 'id'),
            ({'tip': 'task', 'id': 'x', 'titlu': 't' * 141}, 'titlu'),
            ({'tip': 'task', 'id': 'x', 'titlu': 'a\nb'}, 'titlu'),
            ({'tip': 'task', 'id': 'x', 'limita': '0'}, 'limita'),
            ({'tip': 'task', 'id': 'x', 'limita': '21'}, 'limita'),
            ({'tip': 'task', 'id': 'x', 'limita': '-1'}, 'limita'),
            ({'tip': 'task', 'id': 'x', 'limita': 'abc'}, 'limita'),
            ({'tip': 'task', 'id': 'x', 'limita': ''}, 'limita'),
            ({'tip': 'task', 'id': 'x', 'limita': '5.0'}, 'limita'),
        ]
        for params, camp in rele:
            with self.subTest(params=params):
                r = self.urme(**params)
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertEqual(set(r.get_json()), {'error'})
                self.assertTrue(r.get_json()['error'].startswith(camp), r.get_json())

    def test_limitele_de_la_margine_trec(self):
        for params in ({'tip': 'task', 'id': 'x' * 160}, {'tip': 'vault', 'id': 'x' * 400}, {'tip': 'task', 'id': 'x', 'titlu': 't' * 140},
                       {'tip': 'task', 'id': 'x', 'limita': '1'}, {'tip': 'task', 'id': 'x', 'limita': '20'}):
            with self.subTest(params=params):
                self.assertEqual(self.urme(**params).status_code, 200)

    def test_fara_autentificare_401(self):
        self.intreaba()
        r = self.urme(token=None, tip='task', id='task-7')
        self.assertEqual(r.status_code, 401)
        self.assertEqual(self.urme(token='gresit', tip='task', id='task-7').status_code, 401)

    def test_ruta_nu_scrie_nimic(self):
        q = self.intreaba()
        self.raspunde(q)
        inainte = (self.randuri('fir.jsonl'), self.vedere()['fir_rev'])
        self.ok(tip='task', id='task-7')
        self.assertEqual((self.randuri('fir.jsonl'), self.vedere()['fir_rev']), inainte)

    def test_baza_care_pica_da_500_cu_forma_casei(self):
        with self.baza_pica():
            r = self.urme(tip='task', id='task-7')
        self.assertEqual(r.status_code, 500)
        self.assertEqual(set(r.get_json()), {'error'})

    def test_etag_si_304(self):
        self.intreaba()
        r = self.urme(tip='task', id='task-7')
        r2 = self.client.get('/api/asistent/urme?tip=task&id=task-7', headers={**self.h(DEVICE), 'If-None-Match': r.headers['ETag']})
        self.assertEqual(r2.status_code, 304)

    def test_get_anunta_urme(self):
        for token in (DEVICE, FULL):
            self.assertIn('urme', self.vedere(token)['capabilitati'])


class InlocuireV128(Baza):
    """v1.28: mesajul corectat cu Edit inlocuieste mesajul vechi; cel vechi si raspunsurile lui poarta `inlocuit_de`."""

    def mesaj(self, id_):
        return next(m for m in self.vedere()['fir'] if m['id'] == id_)

    def test_vechiul_si_raspunsul_lui_sunt_marcate_in_aceeasi_scriere(self):
        vechi = self.scrie_ion('Ce face serverul acum?').get_json()['id']
        r = self.scrie_asistent(tip='raspuns', text='Merge.', raspuns_la=vechi)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        raspuns = r.get_json()['id']
        alt = self.scrie_asistent(tip='info', text='Altceva').get_json()['id']
        r = self.scrie_ion('Ce face serverul azi?', inlocuieste=vechi)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        nou = r.get_json()['id']
        self.assertEqual(self.mesaj(vechi)['inlocuit_de'], nou)
        self.assertEqual(self.mesaj(raspuns)['inlocuit_de'], nou)
        self.assertIsNone(self.mesaj(alt)['inlocuit_de'])
        self.assertIsNone(self.mesaj(nou)['inlocuit_de'])
        self.assertEqual(self.mesaj(nou)['stare'], 'nou')

    def test_refuzurile(self):
        self.assertEqual(self.scrie_ion('x', inlocuieste='m_ffffff').status_code, 404)
        self.assertEqual(self.scrie_ion('x', inlocuieste='nu-e-id').status_code, 400)
        a = self.scrie_asistent(tip='info', text='Salut').get_json()['id']
        self.assertEqual(self.scrie_ion('x', inlocuieste=a).status_code, 409)
        vechi = self.scrie_ion('primul').get_json()['id']
        self.assertEqual(self.scrie_ion('al doilea', inlocuieste=vechi).status_code, 201)
        self.assertEqual(self.scrie_ion('al treilea', inlocuieste=vechi).status_code, 409)

    def test_capabilitatea(self):
        self.assertIn('inlocuire', self.vedere()['capabilitati'])
