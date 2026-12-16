"""Clasa randurilor din firul asistentului, pentru pagina Work din Torqa (`blueprints/clase_randuri.py`, contractul `/api/asistent` v1.21).

  - tabelul claselor de baza, cate un caz pe fiecare rand: unitatea picata, limita contului Max, itemii din registru dupa prefix si text,
    titlurile din evolve_night, `info`, `rezultat` si alerta necunoscuta (implicit `decizie`);
  - `clasa`/`cheie` explicite din document (fiecare separat; o valoare gresita se ignora si decide tabelul);
  - `repetari` si escaladarea: 3 picari in 3 zile -> cel mai nou `decizie` cu `escaladat`, celelalte `jurnal`; 2 picari la 8 zile -> ambele `jurnal`;
    marginea de exact 7 zile; chei diferite nu se amesteca; ce nu e `jurnal` nu se escaladeaza;
  - mesajele care nu sunt alerta|info|rezultat (chat, brief, raspuns) nu primesc nimic;
  - prin ruta: cheile apar in `GET /api/asistent`, `?dupa=` da aceleasi clase ca raspunsul complet, itemii din registru poarta `clasa`;
  - `POST /api/asistent/fir` cu `clasa` si `cheie`: valori valide pastrate, gresite 400 cu calea campului (nimic scris), fara token 401, dispozitiv 403.
Nicio proba nu atinge reteaua; datele sunt inventate (unitati, masini si id-uri de proba).
"""

import json
import unittest
from datetime import datetime, timedelta, timezone

from _aplicatia import DEVICE
from blueprints import clase_randuri as cr
from test_asistent import ACUM, Baza, item

UNITATE = 'Serviciul „{}” de pe server a picat. Jurnalul și rezultatul sunt în detalii.'
LIMITA = ('Pe {}, limita săptămânală a contului Max e 82% (prag 80%): pornesc doar lucrările urgente până la resetare, '
          'joi 10.12, 08:00. 3 lucrări așteaptă.')
T0 = datetime(2026, 12, 1, 10, 0, 0, tzinfo=timezone.utc)


def z(zile=0, ore=0):
    return (T0 + timedelta(days=zile, hours=ore)).strftime('%Y-%m-%dT%H:%M:%SZ')


def msg(id_, tip='alerta', titlu=None, text='Ceva', item_id=None, ts=None, **extra):
    return dict({'id': id_, 'ts': ts or z(), 'cine': 'asistent', 'tip': tip, 'titlu': titlu, 'text': text, 'item_id': item_id}, **extra)


def unitate(id_, nume='vault-mcp-ziua.service', ts=None, tip='alerta'):
    return msg(id_, tip, 'Serviciu picat pe server', UNITATE.format(nume), ts=ts)


def baza(r):
    return cr.clasa_de_baza(r)


class Tabel(unittest.TestCase):
    """Clasa de baza a unui mesaj singur (fara escaladare)."""

    def test_unitate_picata_e_jurnal_cu_cheia_unitatii(self):
        self.assertEqual(baza(unitate('m_1')), ('jurnal', 'unitate:vault-mcp-ziua.service'))
        self.assertEqual(baza(unitate('m_1', 'claude-rc-desk.service')), ('jurnal', 'unitate:claude-rc-desk.service'))

    def test_unitatea_se_recunoaste_si_dupa_text_fara_titlu(self):
        r = msg('m_1', text=UNITATE.format('snapd-desktop-integration.service'))
        self.assertEqual(baza(r), ('jurnal', 'unitate:snapd-desktop-integration.service'))

    def test_unitate_fara_nume_in_ghilimele_e_jurnal_fara_cheie(self):
        self.assertEqual(baza(msg('m_1', titlu='Serviciu picat pe server', text='A picat ceva')), ('jurnal', None))

    def test_limita_max_e_jurnal_cu_masina_in_cheie(self):
        for masina, cheie in (('IONPC', 'limita:ionpc'), ('PC job', 'limita:pc-job'), ('server', 'limita:server')):
            self.assertEqual(baza(msg('m_1', 'info', text=LIMITA.format(masina))), ('jurnal', cheie), masina)

    def test_limita_max_e_jurnal_si_ca_alerta_si_pe_fereastra_de_5_ore(self):
        text = 'Pe IONPC, limita de 5 ore a contului Max e atinsă: nu pornesc nicio lucrare până la resetare.'
        self.assertEqual(baza(msg('m_1', 'alerta', text=text)), ('jurnal', 'limita:ionpc'))

    def test_caderea_internetului_e_jurnal_cu_cheia_net(self):
        # sonda-net trimite caderea dupa revenire (Ion, 2026-12-16, plansa 12 din Work: nu intreaba nimic)
        r = msg('m_1', 'alerta', 'Căderea internetului pe server',
                'Internetul de pe server a căzut și a revenit; detaliile sunt în detalii.')
        self.assertEqual(baza(r), ('jurnal', 'net:server'))

    def test_itemi_dupa_prefix_si_text(self):
        rand = (
            ('torqa:e5Yx1', 'restant de 1 zi (termen 2026-12-08)', 'decizie'),
            ('torqa:e5Yx1', 'termen azi', 'jurnal'),
            ('torqa:perioada-12', 'perioadă încheiată pe 2026-12-01, proiectul n-a fost mutat; decide în calendar', 'decizie'),
            ('finante:rata-3', 'scadentă mâine', 'mana'),
            ('vault:inbox/nota.md', 'notă nouă în inbox', 'jurnal'),
            ('claude:t42', 'Gata: raportul e în inbox', 'jurnal'),
            ('claude:t42', 'Cere Ion să aleagă varianta', 'decizie'),
            ('claude:t42', 'cere ion o confirmare', 'decizie'),
            ('sistem:santinela:obsidian-pc', 'review restant', 'aprobare'),
            ('sistem:stare:login-ionpc', 'Claude nu mai e logat', 'mana'),
            ('sistem:masina-ionpc', 'Claude pe IONPC e delogat; rulează `claude auth login`', 'mana'),
            ('sistem:masina-pc-job', 'System maintenance: nu a mai raportat', 'jurnal'),
            ('sistem:altceva', 'cere decizia ta', 'jurnal'),
        )
        for item_id, text, asteptat in rand:
            r = msg('m_1', 'alerta', 'Titlu', text, item_id)
            self.assertEqual(baza(r), (asteptat, 'item:' + item_id), (item_id, text))

    def test_item_cu_prefix_necunoscut_urmeaza_tipul(self):
        self.assertEqual(baza(msg('m_1', 'alerta', text='ceva', item_id='mail:t9'))[0], 'decizie')
        self.assertEqual(baza(msg('m_1', 'rezultat', text='ceva', item_id='mail:t9'))[0], 'jurnal')

    def test_titlurile_din_evolve_night(self):
        rand = (
            ('alerta', 'Autentificare Claude pe server', 'Autentificarea expiră în curând.', 'mana', 'noapte:Autentificare Claude pe server'),
            ('alerta', 'Repornire neprogramată', 'Repornirea aprobată nu s-a putut programa. Trebuie dată de mână.', 'mana',
             'noapte:Repornire neprogramată'),
            ('alerta', 'Cereri noi', '2 cereri noi, cel puțin una blochează accesul la server.', 'aprobare', 'noapte:Cereri noi'),
            ('info', 'Cereri noi', '1 cerere nouă pentru tine, în Torq.', 'jurnal', 'noapte:Cereri noi'),
            ('alerta', 'Munca de noapte e în pauză', 'Munca de noapte stă oprită până o repornești.', 'jurnal',
             'noapte:Munca de noapte e în pauză'),
            ('alerta', 'Munca de noapte s-a oprit', 'S-a oprit după două nopți.', 'jurnal', 'noapte:Munca de noapte s-a oprit'),
            ('alerta', 'Munca de noapte a căzut', 'A căzut la sfârșit.', 'jurnal', 'noapte:Munca de noapte a căzut'),
            ('alerta', 'Raportul de noapte', 'Raport, bucla e în pauză.', 'jurnal', 'noapte:Raportul de noapte'),
        )
        for tip, titlu, text, clasa, cheie in rand:
            self.assertEqual(baza(msg('m_1', tip, titlu, text)), (clasa, cheie), (tip, titlu))

    def test_text_despre_loginul_claude_fara_item_e_mana(self):
        r = msg('m_1', 'alerta', 'Claude e delogat', 'Loginul Claude de pe IONPC a expirat; rulează `claude auth login` acolo.')
        self.assertEqual(baza(r), ('mana', None))

    def test_info_e_mereu_jurnal(self):
        self.assertEqual(baza(msg('m_1', 'info', 'Ceva'))[0], 'jurnal')
        self.assertEqual(baza(msg('m_1', 'info', 'Autentificare Claude pe server'))[0], 'jurnal')
        self.assertEqual(baza(msg('m_1', 'info', text='x', item_id='torqa:t1'))[0], 'jurnal')

    def test_rezultat_e_jurnal_afara_de_regulile_de_sus(self):
        self.assertEqual(baza(msg('m_1', 'rezultat', 'Gata: raportul', 'Raportul e în inbox'))[0], 'jurnal')
        self.assertEqual(baza(msg('m_1', 'rezultat', 'Gata', 'Cere Ion o alegere', 'claude:t7'))[0], 'decizie')
        self.assertEqual(baza(msg('m_1', 'rezultat', 'Gata', 'Terminat', 'claude:t7'))[0], 'jurnal')

    def test_alerta_necunoscuta_ramane_decizie(self):
        self.assertEqual(baza(msg('m_1', 'alerta', 'Ceva nou', 'Nu știu ce e asta')), ('decizie', None))
        self.assertEqual(baza(msg('m_1', 'alerta', None, 'Fără titlu')), ('decizie', None))

    def test_alerta_cu_titlu_de_noapte_dar_alt_text_necunoscut_ramane_decizie(self):
        self.assertEqual(baza(msg('m_1', 'alerta', 'Note de noapte nesalvate', 'Raportul e trimis, dar notele nu.'))[0], 'decizie')

    def test_alte_tipuri_nu_au_clasa(self):
        for tip in ('mesaj', 'brief', 'raspuns', 'lucreaza', 'intrebare', 'asteapta', None):
            self.assertIsNone(baza(msg('m_1', tip)), tip)

    def test_diacriticele_si_literele_mari_nu_conteaza(self):
        r = msg('m_1', 'alerta', 'ANRE', 'RESTANT de 1 zi', 'torqa:t1')
        self.assertEqual(baza(r)[0], 'decizie')
        r = msg('m_1', 'alerta', None, 'Trebuie data de mana.')
        self.assertEqual(baza(r)[0], 'mana')
        r = msg('m_1', 'alerta', None, 'Trebuie dată de mână.')      # varianta cu diacritice, cum o scrie evolve_night
        self.assertEqual(baza(r)[0], 'mana')
        r = msg('m_1', 'alerta', 'Cereri noi', 'x')
        self.assertEqual(baza(r)[0], 'aprobare')
        r = msg('m_1', 'alerta', 'Cereri noi', 'x')
        r['titlu'] = 'CERERI NOI'
        self.assertEqual(baza(r)[0], 'aprobare')

    def test_item_id_gol_sau_netext_nu_conteaza_ca_item(self):
        for gol in ('', None, 5):
            r = msg('m_1', 'alerta', 'Ceva', 'x')
            r['item_id'] = gol
            self.assertEqual(baza(r), ('decizie', None), repr(gol))


class Explicit(unittest.TestCase):
    """`clasa` si `cheie` din documentul stocat bat tabelul, fiecare separat."""

    def test_clasa_explicita_bate_tabelul(self):
        self.assertEqual(baza(unitate('m_1') | {'clasa': 'mana'}), ('mana', 'unitate:vault-mcp-ziua.service'))
        self.assertEqual(baza(msg('m_1', 'alerta', 'Ceva nou', 'x', clasa='jurnal')), ('jurnal', None))
        self.assertEqual(baza(msg('m_1', 'info', 'x', 'x', clasa='decizie')), ('decizie', None))

    def test_cheie_explicita_bate_tabelul(self):
        self.assertEqual(baza(unitate('m_1') | {'cheie': 'serviciu:altul'}), ('jurnal', 'serviciu:altul'))
        self.assertEqual(baza(msg('m_1', 'alerta', 'Ceva nou', 'x', cheie='tema:x')), ('decizie', 'tema:x'))

    def test_amandoua_explicite(self):
        self.assertEqual(baza(msg('m_1', 'alerta', 'Ceva', 'x', clasa='aprobare', cheie='k:1')), ('aprobare', 'k:1'))

    def test_valori_gresite_se_ignora(self):
        for clasa in ('urgent', '', 3, None, ['decizie'], 'Decizie'):
            self.assertEqual(baza(unitate('m_1') | {'clasa': clasa})[0], 'jurnal', repr(clasa))
        for cheie in ('', '   ', 'x' * 121, 5, None, ['k']):
            self.assertEqual(baza(unitate('m_1') | {'cheie': cheie})[1], 'unitate:vault-mcp-ziua.service', repr(cheie))

    def test_cheie_de_exact_120_de_caractere_trece(self):
        self.assertEqual(baza(msg('m_1', 'alerta', 'x', 'x', cheie='k' * 120))[1], 'k' * 120)

    def test_cheia_derivata_din_tabel_se_taie_la_120(self):
        r = msg('m_1', 'alerta', 'x', 'restant', item_id='torqa:' + 'a' * 114)
        self.assertEqual(len(baza(r)[1]), 120)

    def test_clasa_explicita_pe_un_tip_fara_clasa_nu_face_nimic(self):
        self.assertIsNone(baza(msg('m_1', 'raspuns', clasa='decizie')))
        self.assertEqual(cr.clasifica([msg('m_1', 'raspuns', clasa='decizie')]), {})


class Escaladare(unittest.TestCase):

    def cl(self, *mesaje):
        return cr.clasifica(list(mesaje))

    def test_trei_picari_in_trei_zile_cel_mai_nou_e_decizie(self):
        r = self.cl(unitate('m_1', ts=z(0)), unitate('m_2', ts=z(1)), unitate('m_3', ts=z(2)))
        self.assertEqual((r['m_1']['clasa'], r['m_1']['repetari']), ('jurnal', 1))
        self.assertEqual((r['m_2']['clasa'], r['m_2']['repetari']), ('jurnal', 2))
        self.assertEqual((r['m_3']['clasa'], r['m_3']['repetari']), ('decizie', 3))
        self.assertTrue(r['m_3']['escaladat'])
        self.assertNotIn('escaladat', r['m_1'])
        self.assertNotIn('escaladat', r['m_2'])
        self.assertEqual({v['cheie'] for v in r.values()}, {'unitate:vault-mcp-ziua.service'})

    def test_a_doua_cadere_de_internet_in_sapte_zile_devine_o_singura_intrebare(self):
        net = lambda id_, ts: msg(id_, 'alerta', 'Căderea internetului pe server', 'A căzut și a revenit.', ts=ts)
        r = self.cl(net('m_1', z(0)), net('m_2', z(3)))
        self.assertEqual(r['m_1']['clasa'], 'jurnal')
        self.assertEqual((r['m_2']['clasa'], r['m_2']['cheie'], r['m_2']['escaladat']), ('decizie', 'net:server', True))

    def test_doua_picari_la_opt_zile_raman_ambele_jurnal(self):
        r = self.cl(unitate('m_1', ts=z(0)), unitate('m_2', ts=z(8)))
        self.assertEqual([(r[i]['clasa'], r[i]['repetari']) for i in ('m_1', 'm_2')], [('jurnal', 1), ('jurnal', 1)])
        self.assertFalse(any('escaladat' in v for v in r.values()))

    def test_marginea_de_sapte_zile_e_inclusa(self):
        r = self.cl(unitate('m_1', ts=z(0)), unitate('m_2', ts=z(7)))
        self.assertEqual((r['m_2']['clasa'], r['m_2']['repetari']), ('decizie', 2))
        r = self.cl(unitate('m_1', ts=z(0)), unitate('m_2', ts=z(7, 1)))             # o ora peste 7 zile
        self.assertEqual((r['m_2']['clasa'], r['m_2']['repetari']), ('jurnal', 1))

    def test_fereastra_se_numara_pana_la_ts_ul_mesajului_nu_pana_acum(self):
        # 0, 5 si 10: mesajul din ziua 10 vede doar ziua 5 si pe el (ziua 0 e la 10 zile)
        r = self.cl(unitate('m_1', ts=z(0)), unitate('m_2', ts=z(5)), unitate('m_3', ts=z(10)))
        self.assertEqual([r[i]['repetari'] for i in ('m_1', 'm_2', 'm_3')], [1, 2, 2])
        self.assertEqual(r['m_3']['clasa'], 'decizie')
        self.assertEqual(r['m_2']['clasa'], 'jurnal')

    def test_chei_diferite_nu_se_amesteca_si_fiecare_isi_escaladeaza_cel_mai_nou(self):
        r = self.cl(unitate('m_1', 'a.service', z(0)), unitate('m_2', 'b.service', z(0, 1)), unitate('m_3', 'a.service', z(1)),
                    unitate('m_4', 'b.service', z(1, 1)), unitate('m_5', 'c.service', z(1, 2)))
        self.assertEqual({i: v['clasa'] for i, v in r.items()},
                         {'m_1': 'jurnal', 'm_2': 'jurnal', 'm_3': 'decizie', 'm_4': 'decizie', 'm_5': 'jurnal'})
        self.assertEqual(r['m_5']['repetari'], 1)

    def test_alte_mesaje_intre_picari_nu_conteaza(self):
        r = self.cl(unitate('m_1', ts=z(0)), msg('m_x', 'mesaj', ts=z(0, 1), cine='ion'), msg('m_y', 'alerta', 'Ceva', 'x', ts=z(0, 2)),
                    unitate('m_2', ts=z(1)))
        self.assertNotIn('m_x', r)
        self.assertEqual(r['m_y']['clasa'], 'decizie')
        self.assertNotIn('escaladat', r['m_y'])
        self.assertEqual((r['m_2']['clasa'], r['m_2']['repetari'], r['m_2']['escaladat']), ('decizie', 2, True))

    def test_decizia_si_mana_de_baza_nu_se_escaladeaza_si_repetari_se_numara_oricum(self):
        r = self.cl(msg('m_1', 'alerta', 'Autentificare Claude pe server', 'a', ts=z(0)),
                    msg('m_2', 'alerta', 'Autentificare Claude pe server', 'a', ts=z(1)),
                    msg('m_3', 'alerta', 'ANRE', 'restant de 1 zi', 'torqa:t1', ts=z(0)),
                    msg('m_4', 'alerta', 'ANRE', 'restant de 2 zile', 'torqa:t1', ts=z(1)))
        self.assertEqual((r['m_2']['clasa'], r['m_2']['repetari']), ('mana', 2))
        self.assertEqual((r['m_4']['clasa'], r['m_4']['repetari']), ('decizie', 2))
        self.assertFalse(any('escaladat' in v for v in r.values()))

    def test_un_task_torqa_reluat_nu_se_escaladeaza(self):
        # taskul e in Today; cand ii trece termenul devine „restant”, deci decizie dupa tabel, nu prin escaladare
        r = self.cl(msg('m_1', 'alerta', 'ANRE', 'termen azi', 'torqa:t1', ts=z(0)),
                    msg('m_2', 'alerta', 'ANRE', 'termen azi', 'torqa:t1', ts=z(1)))
        self.assertEqual((r['m_1']['clasa'], r['m_2']['clasa'], r['m_2']['repetari']), ('jurnal', 'jurnal', 2))
        self.assertNotIn('escaladat', r['m_2'])
        self.assertEqual(r['m_2']['cheie'], 'item:torqa:t1')

    def test_un_item_de_sistem_care_revine_se_escaladeaza(self):
        r = self.cl(msg('m_1', 'alerta', 'Santinela', 'pica', 'sistem:santinela:x', ts=z(0)),
                    msg('m_2', 'alerta', 'Santinela', 'pica', 'sistem:santinela:x', ts=z(1)))
        self.assertEqual((r['m_1']['clasa'], r['m_2']['clasa'], r['m_2']['escaladat']), ('jurnal', 'decizie', True))

    def test_raportul_de_noapte_din_fiecare_noapte_nu_se_escaladeaza(self):
        r = self.cl(msg('m_1', 'info', 'Raportul de noapte', 'Noaptea trecuta: 2 lucruri facute.', ts=z(0)),
                    msg('m_2', 'info', 'Raportul de noapte', 'Noaptea trecuta: un lucru facut.', ts=z(1)))
        self.assertEqual([r[i]['clasa'] for i in ('m_1', 'm_2')], ['jurnal', 'jurnal'])
        self.assertEqual(r['m_2']['repetari'], 2)

    def test_o_nota_din_inbox_care_imbatraneste_nu_se_escaladeaza(self):
        r = self.cl(msg('m_1', 'alerta', 'In inbox de 3 zile: a', 'x', 'vault:inbox/a.md', ts=z(0)),
                    msg('m_2', 'alerta', 'In inbox de 4 zile: a', 'x', 'vault:inbox/a.md', ts=z(1)))
        self.assertEqual([r[i]['clasa'] for i in ('m_1', 'm_2')], ['jurnal', 'jurnal'])

    def test_limita_nu_se_escaladeaza_nici_pe_aceeasi_masina(self):
        r = self.cl(msg('m_1', 'info', text=LIMITA.format('IONPC'), ts=z(0)), msg('m_2', 'info', text=LIMITA.format('server'), ts=z(1)))
        self.assertEqual([r[i]['clasa'] for i in ('m_1', 'm_2')], ['jurnal', 'jurnal'])
        # limita e un anunt: nici pe aceeasi masina nu se escaladeaza, dar repetarile se numara pe masina
        r = self.cl(msg('m_1', 'info', text=LIMITA.format('IONPC'), ts=z(0)), msg('m_2', 'alerta', text=LIMITA.format('IONPC'), ts=z(1)))
        self.assertEqual([r[i]['clasa'] for i in ('m_1', 'm_2')], ['jurnal', 'jurnal'])
        self.assertEqual(r['m_2']['repetari'], 2)

    def test_fara_cheie_repetari_e_null_si_nu_se_escaladeaza(self):
        r = self.cl(msg('m_1', 'info', 'Ceva', 'x', ts=z(0)), msg('m_2', 'info', 'Ceva', 'x', ts=z(1)))
        self.assertEqual(r['m_1'], {'clasa': 'jurnal', 'cheie': None, 'repetari': None})
        self.assertEqual(r['m_2'], {'clasa': 'jurnal', 'cheie': None, 'repetari': None})

    def test_cheia_explicita_jurnal_se_escaladeaza_ca_cea_din_tabel(self):
        r = self.cl(msg('m_1', 'info', 'x', 'x', ts=z(0), clasa='jurnal', cheie='k:1'), msg('m_2', 'info', 'x', 'x', ts=z(1), cheie='k:1'))
        self.assertEqual([r[i]['clasa'] for i in ('m_1', 'm_2')], ['jurnal', 'decizie'])

    def test_ts_ilizibil_numara_o_singura_data_si_nu_strica_ceilalti(self):
        r = self.cl(unitate('m_1', ts='ieri'), unitate('m_2', ts=z(0)), unitate('m_3', ts=z(1)))
        self.assertEqual([r[i]['repetari'] for i in ('m_1', 'm_2', 'm_3')], [1, 1, 2])
        self.assertEqual(r['m_3']['clasa'], 'decizie')
        r = self.cl(unitate('m_1', ts=z(0)), unitate('m_2', ts=5))                  # cel mai nou in fir, dar fara moment: 1 repetare
        self.assertEqual((r['m_2']['clasa'], r['m_2']['repetari']), ('jurnal', 1))

    def test_ts_fara_fus_se_socoteste_utc(self):
        r = self.cl(unitate('m_1', ts='2026-12-01T10:00:00'), unitate('m_2', ts='2026-12-02T10:00:00Z'))
        self.assertEqual(r['m_2']['repetari'], 2)

    def test_lista_goala_si_elemente_stricate(self):
        self.assertEqual(cr.clasifica([]), {})
        self.assertEqual(cr.clasifica([None, 'x', {'tip': 'alerta'}, {'id': 5, 'tip': 'alerta'}]), {})

    def test_clasifica_nu_modifica_mesajele(self):
        m = unitate('m_1')
        copie = dict(m)
        cr.clasifica([m])
        self.assertEqual(m, copie)


class ClaseItem(unittest.TestCase):

    def test_itemul_din_registru_dupa_id_si_de_ce(self):
        self.assertEqual(cr.clasa_item(item('torqa:t1', de_ce='restant de 1 zi (termen 2026-12-08)')), 'decizie')
        self.assertEqual(cr.clasa_item(item('torqa:t1', de_ce='termen azi')), 'jurnal')
        self.assertEqual(cr.clasa_item(item('finante:f1', sursa='torqa', de_ce='scadent')), 'mana')
        self.assertEqual(cr.clasa_item(item('vault:inbox/x.md', de_ce='nota noua')), 'jurnal')
        self.assertEqual(cr.clasa_item(item('claude:t3', sursa='claude', de_ce='Gata')), 'jurnal')
        self.assertEqual(cr.clasa_item(item('claude:t3', sursa='claude', de_ce='Cere Ion un cuvant')), 'decizie')
        self.assertEqual(cr.clasa_item(item('sistem:santinela:obsidian-pc', de_ce='review')), 'aprobare')
        self.assertEqual(cr.clasa_item(item('sistem:stare:login-x', de_ce='delogat')), 'mana')
        self.assertEqual(cr.clasa_item(item('sistem:x', de_ce='altceva')), 'jurnal')

    def test_item_necunoscut_urmeaza_sursa(self):
        self.assertEqual(cr.clasa_item(item('mail:t1', sursa='mail', de_ce='task din mail')), 'decizie')
        self.assertEqual(cr.clasa_item(item('altceva:1', sursa='claude', de_ce='x')), 'jurnal')

    def test_item_stricat_nu_arunca(self):
        self.assertEqual(cr.clasa_item({}), 'decizie')
        self.assertEqual(cr.clasa_item({'id': 'torqa:x', 'de_ce': None}), 'decizie')


class PrinRuta(Baza):
    """`GET /api/asistent` si `POST /api/asistent/fir` (aplicatia reala, ceasul fixat, baza noua)."""

    def posteaza(self, ore=0, **camp):
        self.acum = ACUM + timedelta(hours=ore)
        r = self.scrie_asistent(**camp)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['id']

    def picare(self, ore, nume='vault-mcp-ziua.service'):
        return self.posteaza(ore, tip='alerta', titlu='Serviciu picat pe server', text=UNITATE.format(nume))

    def fir(self, **param):
        r = self.client.get('/api/asistent', headers=self.h(), query_string=param or None)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def dupa_id(self, vedere):
        return {m['id']: m for m in vedere['fir']}

    # ---- GET

    def test_cheile_apar_pe_alerta_info_si_rezultat(self):
        a = self.picare(0)
        i = self.posteaza(1, tip='info', text=LIMITA.format('IONPC'))
        r = self.posteaza(2, tip='rezultat', titlu='Gata: x', text='Raportul e în inbox', item_id='claude:t1')
        m = self.dupa_id(self.fir())
        self.assertEqual({k: m[a][k] for k in ('clasa', 'cheie', 'repetari')},
                         {'clasa': 'jurnal', 'cheie': 'unitate:vault-mcp-ziua.service', 'repetari': 1})
        self.assertEqual({k: m[i][k] for k in ('clasa', 'cheie', 'repetari')}, {'clasa': 'jurnal', 'cheie': 'limita:ionpc', 'repetari': 1})
        self.assertEqual({k: m[r][k] for k in ('clasa', 'cheie', 'repetari')}, {'clasa': 'jurnal', 'cheie': 'item:claude:t1', 'repetari': 1})
        self.assertNotIn('escaladat', m[a])

    def test_alerta_necunoscuta_e_decizie_cu_cheia_null(self):
        a = self.posteaza(0, tip='alerta', titlu='Ceva nou', text='Nu știu ce e')
        m = self.dupa_id(self.fir())[a]
        self.assertEqual((m['clasa'], m['cheie'], m['repetari']), ('decizie', None, None))

    def test_mesajul_lui_ion_brieful_si_raspunsul_nu_primesc_cheile(self):
        self.acum = ACUM
        ion = self.scrie_ion('Salut').get_json()['id']
        brief = self.posteaza(1, tip='brief', titlu='Ziua', text='Puncte')
        raspuns = self.posteaza(2, tip='raspuns', text='Hai')
        m = self.dupa_id(self.fir())
        for id_ in (ion, brief, raspuns):
            for cheie in ('clasa', 'cheie', 'repetari', 'escaladat'):
                self.assertNotIn(cheie, m[id_], (id_, cheie))

    def test_trei_picari_in_trei_zile_prin_ruta(self):
        a, b, c = self.picare(0), self.picare(24), self.picare(48)
        m = self.dupa_id(self.fir())
        self.assertEqual([(m[i]['clasa'], m[i]['repetari']) for i in (a, b, c)], [('jurnal', 1), ('jurnal', 2), ('decizie', 3)])
        self.assertTrue(m[c]['escaladat'])
        self.assertFalse(any('escaladat' in m[i] for i in (a, b)))

    def test_doua_picari_la_opt_zile_raman_jurnal_prin_ruta(self):
        a, b = self.picare(0), self.picare(8 * 24)
        m = self.dupa_id(self.fir())
        self.assertEqual([(m[i]['clasa'], m[i]['repetari']) for i in (a, b)], [('jurnal', 1), ('jurnal', 1)])

    def test_delta_da_aceleasi_clase_ca_raspunsul_complet(self):
        a = self.picare(0)
        rev_a = self.dupa_id(self.fir())[a]['rev']
        b = self.picare(24)
        complet = self.dupa_id(self.fir())
        delta = self.fir(dupa=rev_a)
        self.assertTrue(delta['fir_delta'])
        self.assertEqual([x['id'] for x in delta['fir']], [b])
        self.assertEqual({k: delta['fir'][0][k] for k in ('clasa', 'cheie', 'repetari', 'escaladat')},
                         {k: complet[b][k] for k in ('clasa', 'cheie', 'repetari', 'escaladat')})
        self.assertEqual((complet[b]['clasa'], complet[b]['repetari']), ('decizie', 2))

    def test_filtrul_loc_nu_schimba_clasa_unui_mesaj_cu_aceeasi_cheie_in_acelasi_loc(self):
        self.picare(0), self.picare(24)
        m = self.fir(loc='sistem')['fir']                      # alerta -> loc `sistem`
        self.assertEqual([x['clasa'] for x in m], ['jurnal', 'decizie'])

    def test_clasa_explicita_din_document_se_pastreaza_prin_ruta(self):
        a = self.posteaza(0, tip='alerta', titlu='Ceva nou', text='x', clasa='mana', cheie='tema:x')
        m = self.dupa_id(self.fir())[a]
        self.assertEqual((m['clasa'], m['cheie'], m['repetari']), ('mana', 'tema:x', 1))

    def test_itemii_din_registru_poarta_clasa(self):
        self.pune_ok(item('torqa:t1', de_ce='restant de 1 zi (termen 2026-12-08)'), item('torqa:t2', de_ce='termen azi'),
                     item('sistem:santinela:obsidian-pc', sursa='sistem', de_ce='review'), item('finante:f1', sursa='torqa', de_ce='scadent'))
        items = {it['id']: it for it in self.fir()['registru']['items']}
        self.assertEqual({i: it['clasa'] for i, it in items.items()},
                         {'torqa:t1': 'decizie', 'torqa:t2': 'jurnal', 'sistem:santinela:obsidian-pc': 'aprobare', 'finante:f1': 'mana'})
        self.assertEqual(items['torqa:t1']['titlu'], 'Task restant torqa:t1', 'restul itemului ramane neschimbat')

    def test_registrul_stocat_nu_primeste_clasa(self):
        self.pune_ok(item('torqa:t1'))
        self.assertNotIn('clasa', json.loads(self.fisier('registru.json'))['items'][0])

    # ---- POST

    def test_post_pastreaza_clasa_si_cheia_valide(self):
        r = self.scrie_asistent(tip='alerta', titlu='Ceva', text='x', clasa='aprobare', cheie='k' * 120)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        rand = next(x for x in self.randuri('fir.jsonl') if x['id'] == r.get_json()['id'])
        self.assertEqual((rand['clasa'], rand['cheie']), ('aprobare', 'k' * 120))

    def test_post_fara_ele_nu_pune_nimic_in_document(self):
        r = self.scrie_asistent(tip='alerta', titlu='Ceva', text='x')
        rand = next(x for x in self.randuri('fir.jsonl') if x['id'] == r.get_json()['id'])
        self.assertNotIn('clasa', rand)
        self.assertNotIn('cheie', rand)

    def test_post_cu_null_se_comporta_ca_fara(self):
        r = self.scrie_asistent(tip='alerta', titlu='Ceva', text='x', clasa=None, cheie=None)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        rand = next(x for x in self.randuri('fir.jsonl') if x['id'] == r.get_json()['id'])
        self.assertNotIn('clasa', rand)

    BAD = (
        ('clasa necunoscuta', {'clasa': 'urgent'}, 'corpul.clasa'),
        ('clasa goala', {'clasa': ''}, 'corpul.clasa'),
        ('clasa numar', {'clasa': 1}, 'corpul.clasa'),
        ('clasa lista', {'clasa': ['decizie']}, 'corpul.clasa'),
        ('clasa cu litere mari', {'clasa': 'Decizie'}, 'corpul.clasa'),
        ('cheie goala', {'cheie': ''}, 'corpul.cheie'),
        ('cheie doar spatii', {'cheie': '   '}, 'corpul.cheie'),
        ('cheie peste 120', {'cheie': 'k' * 121}, 'corpul.cheie'),
        ('cheie numar', {'cheie': 5}, 'corpul.cheie'),
        ('cheie obiect', {'cheie': {'a': 1}}, 'corpul.cheie'),
        ('cheie cu rand nou', {'cheie': 'a\nb'}, 'corpul.cheie'),
        ('cheie cu NUL', {'cheie': 'a\u0000b'}, 'corpul.cheie'),
    )

    def test_post_cu_valori_gresite_da_400_cu_calea_si_nu_scrie(self):
        for nume, camp, cale in self.BAD:
            inainte = len(self.randuri('fir.jsonl'))
            r = self.scrie_asistent(tip='alerta', titlu='Ceva', text='x', **camp)
            self.assertEqual(r.status_code, 400, nume)
            self.assertIn(cale, r.get_json()['error'], nume)
            self.assertEqual(len(self.randuri('fir.jsonl')), inainte, nume + ': nimic scris')

    def test_post_pe_un_tip_fara_clasa_da_400(self):
        for tip in ('brief', 'raspuns', 'lucreaza'):
            for camp in ({'clasa': 'jurnal'}, {'cheie': 'k:1'}):
                r = self.scrie_asistent(tip=tip, text='x', **camp)
                self.assertEqual(r.status_code, 400, (tip, camp))
                self.assertIn('doar la alerta|info|rezultat', r.get_json()['error'])

    def test_post_pe_cele_trei_tipuri_primeste_clasa(self):
        for tip in ('alerta', 'info', 'rezultat'):
            r = self.scrie_asistent(tip=tip, text='x', clasa='jurnal', cheie='k:' + tip)
            self.assertEqual(r.status_code, 201, (tip, r.get_data(as_text=True)))

    def test_mesajul_lui_ion_nu_primeste_clasa_si_cheie(self):
        for camp in ({'clasa': 'decizie'}, {'cheie': 'k:1'}):
            r = self.scrie_ion('Salut', **camp)
            self.assertEqual(r.status_code, 400, camp)
            self.assertIn('camp necunoscut', r.get_json()['error'])

    def test_post_fara_token_401_si_cu_dispozitiv_403(self):
        corp = dict(tip='alerta', titlu='Ceva', text='x', clasa='jurnal')
        self.assertEqual(self.scrie_asistent(token=None, **corp).status_code, 401)
        self.assertEqual(self.scrie_asistent(token=DEVICE, **corp).status_code, 403)
        self.assertEqual(self.randuri('fir.jsonl'), [])

    def test_retrimiterea_dubleaza_mesajul_ca_inainte(self):
        a = self.scrie_asistent(tip='alerta', titlu='Ceva', text='x', cheie='k:1').get_json()['id']
        b = self.scrie_asistent(tip='alerta', titlu='Ceva', text='x', cheie='k:1').get_json()['id']
        self.assertNotEqual(a, b)
        self.assertEqual(len(self.randuri('fir.jsonl')), 2)


if __name__ == '__main__':
    unittest.main()
