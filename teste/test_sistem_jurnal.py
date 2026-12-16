"""„Open log” si „motiv” pe pagina System (contractul `/api/sistem` v1.5 si `/api/asistent` v1.29, aditive).

Ce se pazeste, tacut daca se strica:
  - `jurnal_linii`: o linie care arata a secret (token, Bearer, password, `...KEY=`, `PIN=`, tokenuri GitHub/sk-/JWT) se
    inlocuieste, nu ajunge nicaieri; codurile ANSI si caracterele de control dispar, liniile lungi se taie la 240, ramân ultimele 60;
    curatarea e idempotenta (un snapshot stocat se re-valideaza la fiecare citire);
  - `joburi[].jurnal` in snapshot: lista de texte (altceva, sau peste 60 de linii: 400 cu calea campului, snapshot-ul curent neatins);
    se stocheaza curatat; `GET /api/sistem` nu il da, doar `are_jurnal`;
  - `GET /api/sistem/joburi/<sursa>/<id>/jurnal`: 401 fara token, 200 cu tokenul de dispozitiv, 404 la sursa sau job necunoscut
    (si la o forma care nu poate fi un id); `origine` snapshot | journald | lipsa; pe `server` journald-ul bate snapshot-ul si se citeste
    doar ultima rulare, cu argumente fixe (fara shell, id validat); journalctl lipsa sau picat nu strica raspunsul;
  - `istoric[].motiv`: `rezultat` cand decizia a iesit `fail` sau `warn`, null la `ok`, la fara stare si la o decizie anulata;
  - `veghe.picate[].jurnal` (`/api/asistent`): optional, aceleasi reguli, absent cand nu s-a trimis.
"""

import json
import os
import subprocess
from datetime import datetime, timezone
from unittest import mock

import test_asistent
from _aplicatia import DEVICE, FULL, CuAplicatia
from blueprints import jurnal_linii, sistem
from test_sistem import corp, item

ACUM = datetime(2026, 12, 16, 8, 12, 0, tzinfo=timezone.utc)


def job(id_='mail-tasks', **camp):
    j = {'id': id_, 'nume': 'Mail Tasks', 'stare': 'fail', 'ultima': '2026-12-16T06:00:40Z', 'detaliu': 'cod 1'}
    j.update(camp)
    return j


class Curatare(CuAplicatia):
    """Functiile pure din `blueprints/jurnal_linii.py`."""

    def test_liniile_care_arata_a_secret_se_ascund(self):
        periculoase = ['PIF_API_TOKEN=abc', 'Authorization: Bearer abc.def', 'export ANTHROPIC_API_KEY=sk-ant-xyz',
                       'password: hunter2', 'Passwd=1', 'client_secret": "x"', 'SECRET_KEY=1', 'PIF_DASHBOARD_PIN=1234',
                       'pin: 1234', 'ghp_' + 'a' * 30, 'github_pat_11AAAA', 'sk-' + 'b' * 20, 'AKIA' + 'C' * 16,
                       'eyJhbGciOiJI.eyJzdWIiOiIx.abc', 'MY_KEY = 5', 'using credentials from file']
        for linie in periculoase:
            with self.subTest(linie=linie):
                self.assertEqual(jurnal_linii.curata([linie]), [jurnal_linii.LINIE_ASCUNSA])

    def test_liniile_obisnuite_raman(self):
        bune = ['[sync] Knowledge: la zi', 'Finished knowledge-sync.service', 'cod 1', 'pin-ul 5 al GPIO nu raspunde']
        self.assertEqual(jurnal_linii.curata(bune), bune)

    def test_ansi_control_gol_si_lungime(self):
        brut = ['\x1b[31mEROARE\x1b[0m la pas', 'a\x00b\tc', '', '   ', 'x' * 500]
        iesire = jurnal_linii.curata(brut)
        self.assertEqual(iesire[:2], ['EROARE la pas', 'ab c'])
        self.assertEqual(len(iesire), 3, 'liniile goale cad')
        self.assertEqual((len(iesire[2]), iesire[2][-1]), (jurnal_linii.MAX_LINIE, '…'))

    def test_ultimele_60_si_idempotenta(self):
        brut = ['linia %d' % n for n in range(100)] + ['token=1']
        iesire = jurnal_linii.curata(brut)
        self.assertEqual((len(iesire), iesire[0], iesire[-1]), (60, 'linia 41', jurnal_linii.LINIE_ASCUNSA))
        self.assertEqual(jurnal_linii.curata(iesire), iesire)
        lunga = jurnal_linii.curata(['y' * 1000])
        self.assertEqual(jurnal_linii.curata(lunga), lunga)


class BazaJurnal(CuAplicatia):
    """Directorul sistemului temporar si ajutoarele; fara teste proprii (ca sa nu le mostenesti de doua ori)."""

    def setUp(self):
        super().setUp()
        self.dir = os.path.join(self.dir_temp(), 'sistem')
        self.patch(sistem, 'DIR_SISTEM', self.dir)
        self.patch(sistem, '_acum', lambda: ACUM)

    def pune(self, sursa, cuprins, token=FULL):
        return self.client.put('/api/sistem/sursa/' + sursa, json=cuprins, headers=self.bearer(token) if token else {})

    def pune_ok(self, sursa, cuprins):
        r = self.pune(sursa, cuprins)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

    def octeti(self, sursa='pc-job'):
        with open(os.path.join(self.dir, sursa + '.json'), 'rb') as fh:
            return fh.read()

    def jurnal(self, sursa, id_, token=FULL):
        return self.client.get('/api/sistem/joburi/%s/%s/jurnal' % (sursa, id_),
                               headers=self.bearer(token) if token else {})

    def masina(self, sursa):
        r = self.client.get('/api/sistem', headers=self.bearer(FULL))
        return next(m for m in r.get_json()['masini'] if m['sursa'] == sursa)


class JurnalJob(BazaJurnal):

    # --- snapshot

    def test_jurnalul_se_stocheaza_curatat_si_nu_intra_in_vedere(self):
        self.pune_ok('pc-job', corp('pc-job', joburi=[job(jurnal=['pornesc', 'PIF_API_TOKEN=abc', '\x1b[1mgata\x1b[0m']),
                                                     job('knowledge-sync', nume='Knowledge Sync', stare='ok')]))
        brut = json.loads(self.octeti().decode('utf-8'))
        self.assertEqual(brut['joburi'][0]['jurnal'], ['pornesc', jurnal_linii.LINIE_ASCUNSA, 'gata'])
        self.assertNotIn('abc', json.dumps(brut))
        joburi = self.masina('pc-job')['joburi']
        self.assertEqual([(j['id'], j['are_jurnal']) for j in joburi], [('mail-tasks', True), ('knowledge-sync', False)])
        self.assertNotIn('jurnal', joburi[0])

    def test_jurnal_gol_se_scoate(self):
        self.pune_ok('pc-job', corp('pc-job', joburi=[job(jurnal=['', '  '])]))
        brut = json.loads(self.octeti().decode('utf-8'))
        self.assertNotIn('jurnal', brut['joburi'][0])
        self.assertFalse(self.masina('pc-job')['joburi'][0]['are_jurnal'])

    def test_jurnal_gresit_da_400_cu_calea_si_nu_atinge_snapshot_ul(self):
        self.pune_ok('pc-job', corp('pc-job', joburi=[job(jurnal=['ok'])]))
        inainte = self.octeti()
        for nume, jurnal in (('text', 'o singura linie'), ('numar', [1, 2]), ('null', None), ('dict', {'a': 1}),
                             ('prea multe', ['x'] * 61)):
            with self.subTest(nume):
                r = self.pune('pc-job', corp('pc-job', generat='2026-12-16T08:00:00Z', joburi=[job(jurnal=jurnal)]))
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn('joburi[0].jurnal', r.get_json()['error'])
        self.assertEqual(self.octeti(), inainte)

    def test_60_de_linii_sunt_bune_si_snapshot_ul_ramane_sub_limita(self):
        self.pune_ok('pc-job', corp('pc-job', joburi=[job('j%d' % n, jurnal=['z' * 300] * 60) for n in range(50)]))
        self.assertEqual(len(self.masina('pc-job')['joburi']), 50)

    def test_retrimiterea_aceluiasi_snapshot_lasa_acelasi_fisier(self):
        c = corp('pc-job', joburi=[job(jurnal=['a', 'token=1'])])
        self.pune_ok('pc-job', c)
        unu = self.octeti()
        self.pune_ok('pc-job', c)
        self.assertEqual(self.octeti(), unu)

    # --- ruta

    def test_ruta_da_liniile_din_snapshot(self):
        self.pune_ok('pc-job', corp('pc-job', joburi=[job(jurnal=['pornesc', 'cod 1'])]))
        r = self.jurnal('pc-job', 'mail-tasks')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json(), {'sursa': 'pc-job', 'id': 'mail-tasks', 'nume': 'Mail Tasks', 'origine': 'snapshot',
                                        'generat': '2026-11-17T08:00:03Z', 'linii': ['pornesc', 'cod 1']})

    def test_ruta_fara_jurnal_da_lipsa(self):
        self.pune_ok('pc-job', corp('pc-job', joburi=[job()]))
        r = self.jurnal('pc-job', 'mail-tasks')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json(), {'sursa': 'pc-job', 'id': 'mail-tasks', 'nume': 'Mail Tasks', 'origine': 'lipsa',
                                        'generat': '2026-12-16T08:12:00Z', 'linii': []})

    def test_ruta_cere_autentificare_si_accepta_dispozitivul(self):
        self.pune_ok('pc-job', corp('pc-job', joburi=[job(jurnal=['a'])]))
        self.assertEqual(self.jurnal('pc-job', 'mail-tasks', token=None).status_code, 401)
        self.assertEqual(self.jurnal('pc-job', 'mail-tasks', token='gresit').status_code, 401)
        self.assertEqual(self.jurnal('pc-job', 'mail-tasks', token=DEVICE).status_code, 200)

    def test_ruta_404_la_necunoscut(self):
        self.pune_ok('pc-job', corp('pc-job', joburi=[job(jurnal=['a'])]))
        for sursa, id_ in (('pc-job', 'altul'), ('ionpc', 'mail-tasks'), ('amanari', 'mail-tasks'), ('PC', 'mail-tasks'),
                           ('pc-job', 'mail-tasks%20x'), ('pc-job', '..')):
            with self.subTest(sursa=sursa, id_=id_):
                self.assertEqual(self.jurnal(sursa, id_).status_code, 404)

    def test_ruta_nu_ghiceste_un_job_dintr_un_snapshot_vechi_fara_joburi(self):
        self.pune_ok('pc-job', corp('pc-job'))
        self.assertEqual(self.jurnal('pc-job', 'mail-tasks').status_code, 404)


def intrare(mesaj, ts_us, inv=None, camp='_SYSTEMD_INVOCATION_ID'):
    e = {'MESSAGE': mesaj, '__REALTIME_TIMESTAMP': str(ts_us)}
    if inv:
        e[camp] = inv
    return json.dumps(e)


TS = int(datetime(2026, 12, 16, 7, 30, 5, tzinfo=timezone.utc).timestamp() * 1_000_000)


def rezultat(*randuri, cod=0):
    return subprocess.CompletedProcess(['journalctl'], cod, stdout='\n'.join(randuri).encode('utf-8'), stderr=b'')


class JurnalServer(BazaJurnal):
    """Sursa `server`: journald la cerere, doar ultima rulare."""

    def setUp(self):
        super().setUp()
        self.pune_ok('server', corp('server', joburi=[job('knowledge-sync', nume='Knowledge Sync', jurnal=['din snapshot'])]))
        self.patch(sistem.shutil, 'which', lambda nume: '/usr/bin/journalctl')

    def cu_journald(self, rez):
        run = mock.Mock(side_effect=rez) if isinstance(rez, Exception) else mock.Mock(return_value=rez)
        self.patch(sistem.subprocess, 'run', run)
        return run

    def test_citeste_doar_ultima_rulare_cu_argumente_fixe(self):
        run = self.cu_journald(rezultat(
            intrare('Starting vechi', TS, 'aaa', 'USER_INVOCATION_ID'),
            intrare('[sync] vechi', TS, 'aaa'),
            intrare('Starting nou', TS + 1_000_000, 'bbb', 'USER_INVOCATION_ID'),
            intrare('[sync] Knowledge: la zi', TS + 2_000_000, 'bbb'),
            intrare('PIF_API_TOKEN=abc', TS + 3_000_000, 'bbb'),
            intrare('Finished nou', TS + 4_000_000, 'bbb', 'USER_INVOCATION_ID')))
        r = self.jurnal('server', 'knowledge-sync')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        j = r.get_json()
        self.assertEqual((j['origine'], j['generat']), ('journald', '2026-12-16T08:12:00Z'))
        self.assertEqual(j['linii'], ['2026-12-16 07:30:06 Starting nou', '2026-12-16 07:30:07 [sync] Knowledge: la zi',
                                      jurnal_linii.LINIE_ASCUNSA, '2026-12-16 07:30:09 Finished nou'])
        argv = run.call_args.args[0]
        self.assertEqual(argv[1:], ['--user', '-u', 'knowledge-sync.service', '-n', '400', '--no-pager', '-o', 'json'])
        self.assertIsInstance(argv, list)
        self.assertFalse(run.call_args.kwargs.get('shell'))
        self.assertEqual(run.call_args.kwargs['timeout'], 5)
        self.assertEqual(run.call_args.kwargs['env'], {'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8'})

    def test_mesajul_pe_mai_multe_randuri_si_binar(self):
        self.cu_journald(rezultat(intrare('unu\ndoi', TS, 'x'), json.dumps({'MESSAGE': [1, 2, 3], '__REALTIME_TIMESTAMP': str(TS)}),
                                  'nu e json'))
        self.assertEqual(self.jurnal('server', 'knowledge-sync').get_json()['linii'],
                         ['2026-12-16 07:30:05 unu', '2026-12-16 07:30:05 doi'])

    def test_fara_nimic_in_journal_ramane_snapshot_ul(self):
        self.cu_journald(rezultat())
        j = self.jurnal('server', 'knowledge-sync').get_json()
        self.assertEqual((j['origine'], j['linii'], j['generat']), ('snapshot', ['din snapshot'], '2026-11-17T08:00:03Z'))

    def test_journalctl_picat_nu_strica_raspunsul(self):
        for rez in (rezultat(cod=1), subprocess.TimeoutExpired('journalctl', 5), FileNotFoundError('journalctl')):
            with self.subTest(str(rez)[:40]):
                self.cu_journald(rez)
                r = self.jurnal('server', 'knowledge-sync')
                self.assertEqual(r.status_code, 200)
                self.assertEqual((r.get_json()['origine'], r.get_json()['linii']), ('snapshot', ['din snapshot']))

    def test_un_id_care_nu_e_unitate_nu_ajunge_la_journalctl(self):
        self.pune_ok('server', corp('server', generat='2026-12-16T08:00:00Z', joburi=[job('Rau Id!', jurnal=['x']), job('-u', jurnal=['y'])]))
        run = self.cu_journald(rezultat(intrare('nu', TS)))
        for id_, linii in (('Rau%20Id%21', ['x']), ('-u', ['y'])):
            with self.subTest(id_):
                j = self.jurnal('server', id_).get_json()
                self.assertEqual((j['origine'], j['linii']), ('snapshot', linii))
        run.assert_not_called()

    def test_are_jurnal_pe_server_depinde_de_journalctl(self):
        self.pune_ok('server', corp('server', generat='2026-12-16T08:00:00Z', joburi=[job('knowledge-sync', stare='ok'),
                                                                                       job('fara-nimic', stare='ok')]))
        self.assertTrue(all(j['are_jurnal'] for j in self.masina('server')['joburi']))
        self.patch(sistem.shutil, 'which', lambda nume: None)
        self.assertFalse(any(j['are_jurnal'] for j in self.masina('server')['joburi']))
        r = self.jurnal('server', 'fara-nimic')
        self.assertEqual((r.status_code, r.get_json()['origine'], r.get_json()['linii']), (200, 'lipsa', []))

    def test_alta_sursa_nu_cheama_journalctl(self):
        self.pune_ok('pc-job', corp('pc-job', joburi=[job(jurnal=['a'])]))
        run = self.cu_journald(rezultat(intrare('nu', TS)))
        self.assertEqual(self.jurnal('pc-job', 'mail-tasks').get_json()['origine'], 'snapshot')
        run.assert_not_called()


class MotivIstoric(CuAplicatia):
    """`istoric[].motiv`: de ce a iesit rau o decizie terminata."""

    def setUp(self):
        super().setUp()
        self.dir = os.path.join(self.dir_temp(), 'sistem')
        self.patch(sistem, 'DIR_SISTEM', self.dir)
        self.patch(sistem, '_acum', lambda: ACUM)
        optiuni = [{'id': 'aprob', 'label': 'Approve', 'stil': 'filled'}]
        r = self.client.put('/api/sistem/sursa/pc-job', headers=self.bearer(FULL), json=corp(
            'pc-job', *[item('P-%d' % n, 'decide', optiuni=optiuni) for n in range(1, 6)]))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

    def termina(self, id_, **consumat):
        uid = self.client.post('/api/sistem/decizie', json={'id': id_, 'optiune': 'aprob'}, headers=self.bearer(FULL)).get_json()['uid']
        if consumat:
            r = self.client.post('/api/sistem/decizii/%s/consumat' % uid, json=consumat, headers=self.bearer(FULL))
        else:
            r = self.client.post('/api/sistem/decizie/%s/anulare' % uid, json={}, headers=self.bearer(FULL))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return uid

    def test_motiv_doar_la_fail_si_warn(self):
        u1 = self.termina('P-1', rezultat='Licența TS6271 a expirat', stare='fail')
        u2 = self.termina('P-2', rezultat='Reparat parțial:\n  2 din 3', stare='warn')
        u3 = self.termina('P-3', rezultat='aplicat', stare='ok')
        u4 = self.termina('P-4', rezultat='aplicat')                  # consumator vechi, fara `stare`
        u5 = self.termina('P-5')                                       # anulata
        istoric = {r['uid']: r for r in self.client.get('/api/sistem', headers=self.bearer(FULL)).get_json()['istoric']}
        self.assertEqual({u: istoric[u]['motiv'] for u in (u1, u2, u3, u4, u5)},
                         {u1: 'Licența TS6271 a expirat', u2: 'Reparat parțial: 2 din 3', u3: None, u4: None, u5: None})
        self.assertEqual(istoric[u1]['rezultat'], 'Licența TS6271 a expirat', '`rezultat` ramane cum era')

    def test_decizie_in_asteptare_nu_e_in_istoric(self):
        self.client.post('/api/sistem/decizie', json={'id': 'P-1', 'optiune': 'aprob'}, headers=self.bearer(FULL))
        self.assertEqual(self.client.get('/api/sistem', headers=self.bearer(FULL)).get_json()['istoric'], [])


class JurnalVeghe(test_asistent.Baza):
    """`veghe.picate[].jurnal` din registrul asistentului (v1.29)."""

    def trimite(self, picate):
        r = test_asistent.registru(test_asistent.item())
        r['veghe']['picate'] = picate
        return self.pune(r)

    def test_jurnalul_unei_verificari_trece_curatat(self):
        r = self.trimite([{'nume': 'timer erori-torqa', 'detaliu': 'n-a mai rulat la timp',
                           'jurnal': ['pornesc', 'Authorization: Bearer abc', '\x1b[31mgata\x1b[0m']},
                          {'nume': 'disc /', 'detaliu': '91%'}])
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        picate = self.vedere()['veghe']['picate']
        self.assertEqual(picate[0]['jurnal'], ['pornesc', jurnal_linii.LINIE_ASCUNSA, 'gata'])
        self.assertNotIn('jurnal', picate[1], 'fara jurnal trimis, cheia lipseste (forma veche)')

    def test_jurnal_gol_se_scoate(self):
        self.assertEqual(self.trimite([{'nume': 'a', 'detaliu': '', 'jurnal': []}]).status_code, 200)
        self.assertNotIn('jurnal', self.vedere()['veghe']['picate'][0])

    def test_jurnal_gresit_da_400_cu_calea(self):
        for nume, jurnal in (('text', 'o linie'), ('numar', [1]), ('null', None), ('prea multe', ['x'] * 61)):
            with self.subTest(nume):
                r = self.trimite([{'nume': 'a', 'detaliu': '', 'jurnal': jurnal}])
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
                self.assertIn('veghe.picate[0].jurnal', r.get_json()['error'])

    def test_fara_token_401(self):
        r = self.client.put('/api/asistent/registru', json=test_asistent.registru())
        self.assertEqual(r.status_code, 401)
