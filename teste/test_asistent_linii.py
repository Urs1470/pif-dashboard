"""Actiunile din Work pe randuri care nu sunt itemi de registru (`/api/asistent` v1.30, aditiv).

Ce se pazeste, tacut daca se strica:
  - `POST /fir/<id>/lucrare` {actiune: reincearca|maine|anuleaza, zile?}: pune in coada de actiuni (`GET /actiuni`, cea pe care o aplica asistentul) un rand
    pe `claude:<task_id>` cu actiunea `claude`, `amana` (cu `zile`, implicit 1, 1-31, doar la maine) sau `anuleaza`; 201 {uid, item_id, actiune};
    aceeasi actiune inca in asteptare = 200 cu `deja: true` si acelasi uid, alta actiune in asteptare pe task = 409, dupa consum o actiune noua se accepta;
  - 401 fara token, 404 la id invalid sau necunoscut, 409 la un mesaj care nu e linie `lucreaza`/`info` a asistentului, fara `task_id`, sau `anuleaza` pe `info`,
    400 la corp gresit (camp necunoscut, actiune necunoscuta, `zile` in afara 1-31 sau la alta actiune);
  - `POST /fir/<id>/urmarire` {text?}: un mesaj al lui Ion cu `raspuns_la` = mesajul asistentului (text standard cand lipseste), 201 {id}; cat e `nou`/`preluat`
    a doua cerere da 200 {id, deja: true} fara mesaj nou, dupa ce s-a terminat o cerere noua face alt mesaj; 404/409/400/401, intra in cele 30 pe ora;
  - `/fir/<replyTo>/oprire` nu anuleaza un lucru din coada: mesajul lui Ion e `gata`, deci 409;
  - capabilitatea `actiuni-linie`; vederea (`GET /api/asistent`) nu schimba forma mesajelor.
"""

from _aplicatia import DEVICE
from test_asistent import Baza


class Linii(Baza):

    def linie(self, tip='lucreaza', **camp):
        corp = {'tip': tip, 'text': 'Rulează pe IONPC', 'task_id': '1234', 'masina': 'ionpc', 'loc': 'lucru'}
        corp.update(camp)
        r = self.scrie_asistent(**corp)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['id']

    def lucrare(self, id_, actiune='reincearca', token=DEVICE, **camp):
        return self.client.post('/api/asistent/fir/%s/lucrare' % id_, json={'actiune': actiune, **camp}, headers=self.h(token))

    def in_asteptare(self):
        return self.actiuni(stare='asteapta').get_json()

    # --- lucrare

    def test_reincearca_pune_claude_pe_taskul_liniei(self):
        id_ = self.linie('info')
        r = self.lucrare(id_)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        j = r.get_json()
        self.assertEqual((j['item_id'], j['actiune']), ('claude:1234', 'reincearca'))
        (a,) = self.in_asteptare()
        self.assertEqual((a['uid'], a['item_id'], a['actiune'], a['zile'], a['din']), (j['uid'], 'claude:1234', 'claude', None, 'pagina'))

    def test_maine_pune_amana_cu_zile(self):
        id_ = self.linie('info')
        self.assertEqual(self.lucrare(id_, 'maine').status_code, 201)
        self.assertEqual([(a['actiune'], a['zile']) for a in self.in_asteptare()], [('amana', 1)])
        self.consuma(self.in_asteptare()[0]['uid'])
        self.assertEqual(self.lucrare(id_, 'maine', zile=7).status_code, 201)
        self.assertEqual([(a['actiune'], a['zile']) for a in self.in_asteptare()], [('amana', 7)])

    def test_anuleaza_doar_pe_lucreaza(self):
        self.assertEqual(self.lucrare(self.linie('lucreaza'), 'anuleaza').status_code, 201)
        self.assertEqual([a['actiune'] for a in self.in_asteptare()], ['anuleaza'])
        r = self.lucrare(self.linie('info', task_id='99'), 'anuleaza')
        self.assertEqual(r.status_code, 409, r.get_data(as_text=True))

    def test_aceeasi_actiune_de_doua_ori_da_acelasi_uid(self):
        id_ = self.linie()
        prima = self.lucrare(id_).get_json()
        a_doua = self.lucrare(id_)
        self.assertEqual(a_doua.status_code, 200)
        self.assertEqual(a_doua.get_json(), {'uid': prima['uid'], 'item_id': 'claude:1234', 'actiune': 'reincearca', 'deja': True})
        self.assertEqual(len(self.in_asteptare()), 1)

    def test_alta_actiune_pe_acelasi_task_cat_asteapta_da_409_apoi_trece(self):
        id_ = self.linie()
        uid = self.lucrare(id_).get_json()['uid']
        r = self.lucrare(id_, 'maine')
        self.assertEqual(r.status_code, 409, r.get_data(as_text=True))
        self.assertEqual(self.lucrare(id_, 'maine', zile=3).status_code, 409)
        self.assertEqual(self.consuma(uid).status_code, 200)
        self.assertEqual(self.lucrare(id_, 'maine').status_code, 201, 'dupa consum, o actiune noua')
        self.assertEqual(self.lucrare(id_, 'maine', zile=2).status_code, 409, 'alte `zile` = alta actiune')

    def test_refuzurile(self):
        id_ = self.linie()
        self.assertEqual(self.lucrare(id_, token=None).status_code, 401)
        self.assertEqual(self.lucrare(id_, token='gresit').status_code, 401)
        for nume, cale in (('id invalid', 'nu-e-id'), ('necunoscut', 'm_ffffff')):
            with self.subTest(nume):
                self.assertEqual(self.lucrare(cale).status_code, 404)
        ion = self.scrie_ion().get_json()['id']
        self.assertEqual(self.lucrare(ion).status_code, 409, 'mesajul lui Ion')
        self.assertEqual(self.lucrare(self.linie('raspuns')).status_code, 409, 'alt tip')
        r = self.lucrare(self.linie(task_id=None))
        self.assertEqual(r.status_code, 409, 'fara task_id')
        self.assertEqual(self.in_asteptare(), [])

    def test_corp_gresit_da_400(self):
        id_ = self.linie()
        for nume, corp in (('actiune lipsa', {}), ('actiune necunoscuta', {'actiune': 'sterge'}), ('camp in plus', {'actiune': 'maine', 'x': 1}),
                           ('zile la alta actiune', {'actiune': 'reincearca', 'zile': 2}), ('zile 0', {'actiune': 'maine', 'zile': 0}),
                           ('zile 32', {'actiune': 'maine', 'zile': 32}), ('zile text', {'actiune': 'maine', 'zile': '2'}),
                           ('zile bool', {'actiune': 'maine', 'zile': True})):
            with self.subTest(nume):
                r = self.client.post('/api/asistent/fir/%s/lucrare' % id_, json=corp, headers=self.h(DEVICE))
                self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
        self.assertEqual(self.in_asteptare(), [])

    def test_task_id_cu_caractere_nepermise_nu_ajunge_in_item(self):
        id_ = self.linie(task_id='a b')
        self.assertEqual(self.lucrare(id_).status_code, 409)

    def test_oprire_pe_cererea_unui_lucru_din_coada_nu_il_anuleaza(self):
        ion = self.scrie_ion('Fa lucrarea').get_json()['id']
        self.assertEqual(self.stare(ion, 'gata', task_id='1234').status_code, 200)
        queued = self.linie(raspuns_la=ion)
        self.assertEqual(self.client.post('/api/asistent/fir/%s/oprire' % ion, headers=self.h(DEVICE)).status_code, 409)
        self.assertEqual(self.lucrare(queued, 'anuleaza').status_code, 201, 'anularea unui lucru neinceput are drumul ei')

    def test_vederea_nu_schimba_forma_mesajului(self):
        id_ = self.linie()
        inainte = next(m for m in self.vedere()['fir'] if m['id'] == id_)
        self.lucrare(id_)
        self.assertEqual(next(m for m in self.vedere()['fir'] if m['id'] == id_), inainte)

    def test_capabilitatea(self):
        self.assertIn('actiuni-linie', self.vedere()['capabilitati'])


class Urmarire(Baza):

    def rezultat(self):
        r = self.scrie_asistent(tip='rezultat', text='Gata: raportul', loc='activitate')
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['id']

    def urmareste(self, id_, token=DEVICE, **corp):
        return self.client.post('/api/asistent/fir/%s/urmarire' % id_, json=corp, headers=self.h(token))

    def mesaj(self, id_):
        return next(m for m in self.vedere()['fir'] if m['id'] == id_)

    def test_text_standard_si_text_scris(self):
        a, b = self.rezultat(), self.rezultat()
        r = self.urmareste(a)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        m = self.mesaj(r.get_json()['id'])
        self.assertEqual((m['cine'], m['raspuns_la'], m['stare'], m['text'], m['via']), ('ion', a, 'nou', 'Continuă de aici: ce urmează la lucrarea asta?', 'dispozitiv'))
        r = self.urmareste(b, text='Mai verifica o data cifrele')
        self.assertEqual(self.mesaj(r.get_json()['id'])['text'], 'Mai verifica o data cifrele')

    def test_a_doua_cerere_cat_e_nou_sau_preluat_nu_face_mesaj(self):
        a = self.rezultat()
        prima = self.urmareste(a).get_json()['id']
        n = len(self.vedere()['fir'])
        r = self.urmareste(a, text='alt text')
        self.assertEqual((r.status_code, r.get_json()), (200, {'id': prima, 'deja': True}))
        self.assertEqual(len(self.vedere()['fir']), n)
        self.assertEqual(self.stare(prima, 'preluat').status_code, 200)
        self.assertEqual(self.urmareste(a).get_json(), {'id': prima, 'deja': True})

    def test_dupa_ce_s_a_terminat_o_noua_urmarire_face_alt_mesaj(self):
        a = self.rezultat()
        prima = self.urmareste(a).get_json()['id']
        self.assertEqual(self.stare(prima, 'gata').status_code, 200)
        r = self.urmareste(a)
        self.assertEqual(r.status_code, 201)
        self.assertNotEqual(r.get_json()['id'], prima)

    def test_forma_mesajului_asistentului_ramane_aceeasi(self):
        a = self.rezultat()
        inainte = set(self.mesaj(a))
        self.urmareste(a)
        self.assertEqual(set(self.mesaj(a)), inainte)

    def test_refuzurile(self):
        a = self.rezultat()
        self.assertEqual(self.urmareste(a, token=None).status_code, 401)
        self.assertEqual(self.urmareste('nu-e-id').status_code, 404)
        self.assertEqual(self.urmareste('m_ffffff').status_code, 404)
        ion = self.scrie_ion().get_json()['id']
        self.assertEqual(self.urmareste(ion).status_code, 409)
        for nume, corp in (('camp in plus', {'x': 1}), ('text gol', {'text': ' '}), ('text lung', {'text': 'x' * 2001}),
                           ('text cu control', {'text': 'a\x00b'}), ('text numar', {'text': 5})):
            with self.subTest(nume):
                self.assertEqual(self.urmareste(a, **corp).status_code, 400)
        self.assertEqual([m for m in self.vedere()['fir'] if m.get('raspuns_la') == a], [])

    def test_corp_absent_e_corp_gol(self):
        a = self.rezultat()
        r = self.client.post('/api/asistent/fir/%s/urmarire' % a, headers=self.h(DEVICE))
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))

    def test_intra_in_cele_30_pe_ora(self):
        ids = [self.rezultat() for _ in range(31)]
        coduri = [self.urmareste(i).status_code for i in ids]
        self.assertEqual((coduri.count(201), coduri[-1]), (30, 429))
