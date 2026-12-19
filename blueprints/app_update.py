# App Update Blueprint
# Distributia aplicatiei Android, de pe serverul propriu.
#
# DE CE EXISTA. Aplicatia nu vine dintr-un magazin, deci nimeni nu-i spune ca a
# aparut o versiune noua. Interfata se actualizeaza singura (WebView-ul incarca
# aplicatia live), dar CARCASA nativa — permisiuni, plugin-uri, versiune de
# Capacitor — nu. Fara ruta asta, singurul mecanism e „Ion isi aminteste sa
# intrebe", adica exact felul de intretinere care nu se face.
#
# Android NU permite unei aplicatii instalate lateral sa se actualizeze in
# tacere: dialogul de instalare il apesi tu. Ce se automatizeaza aici e tot
# restul — aflatul, descarcatul, si predarea fisierului catre instalator.
#
# UNDE STA APK-ul: in `uploads/app/`, adica in AFARA gitului (`uploads/` e
# gitignored). Nu prin repo: 5 MB per versiune ar ramane pentru totdeauna in
# istoric, iar deploy-ul (`git reset --hard`) le-ar tara pe toate la fiecare
# repornire. Build-ul il urca cu tokenul de masina, ca `/api/deploy`.
#
# SEMNATURA e contractul pe care se sprijine totul: Android accepta o
# actualizare doar daca e semnata cu ACEEASI cheie ca aplicatia instalata. De
# aceea cheia de release a APK-urilor sta in afara depozitului si nu se pierde;
# acum o foloseste build-ul Torqa, din repo-ul Torqa (aici nu exista cod Android).
#
# CANALE. Un singur canal: `torqa` (`org.iupif.torqa`, build propriu din Super
# Productivity). Canalul `pif` (aplicatia veche `org.iupif.pif`, un WebView peste site)
# a plecat pe 2026-10-03, dupa retragerea interfetei vechi; fisierele lui din
# `uploads/app/` (`pif.apk`, `meta.json`) nu se mai servesc si nu le sterge codul.
# `canal=` ramane obligatoriu si la URCARE si la CITIRE: lipsa lui, o valoare
# necunoscuta (si `pif`) si una GOALA dau 400 — un apel fara canal nu are voie sa
# cada pe un canal implicit.

import hashlib
import json
import logging
import os
import re
import time
from datetime import datetime

from flask import Blueprint, jsonify, request, send_file

from utils import blocare_fisier, login_required, _check_api_token, UPLOAD_FOLDER

logger = logging.getLogger('pif_dashboard')

app_update_bp = Blueprint('app_update', __name__)

DIR_APP = os.path.join(UPLOAD_FOLDER, 'app')

# canal -> (fisierul APK, fisierul de meta, prefixul numelui la descarcare).
CANALE = {
    'torqa': ('torqa.apk', 'torqa-meta.json', 'torqa'),
}

# Semnatura ZIP. Un APK E o arhiva zip; daca primele doua octete nu sunt „PK",
# fisierul nu e ce spune ca e si nu are rost sa ajunga pe telefon.
MAGIC_ZIP = b'PK'
MAX_APK = 100 * 1024 * 1024


def _canal(valoare):
    """Numele canalului pentru valoarea primita, sau None daca nu exista. Lipsa
    parametrului se trateaza inainte, de cel care cheama (`_canal_lipsa`)."""
    nume = valoare.strip().lower()
    return nume if nume in CANALE else None


def _canal_cerut(brut):
    """(canal, None) sau (None, raspunsul 400): lipsa e altceva decat o valoare rea."""
    if brut is None:
        return None, _canal_lipsa()
    canal = _canal(brut)
    if canal is None:
        return None, _canal_necunoscut(brut)
    return canal, None


def _cai(canal):
    """(cale APK, cale meta) ale canalului. Citeste `DIR_APP` la apel, nu la import,
    ca testele sa-l poata muta intr-un director temporar."""
    apk, meta, _ = CANALE[canal]
    return os.path.join(DIR_APP, apk), os.path.join(DIR_APP, meta)


def _canal_necunoscut(valoare):
    return jsonify({'error': 'Canal necunoscut: %r (canale: %s).'
                             % (valoare, ', '.join(sorted(CANALE)))}), 400


def _canal_lipsa():
    return jsonify({'error': 'Lipseste `canal` (canale: %s). Nu exista canal implicit.'
                             % ', '.join(sorted(CANALE))}), 400


def _meta(canal):
    try:
        with open(_cai(canal)[1], encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


@app_update_bp.route('/api/app/upload', methods=['POST'])
def app_upload():
    """Urca un APK nou. Doar masina-la-masina (Bearer), ca `/api/deploy`.

    Deliberat FARA sesiune: singurul care urca e scriptul de build, iar o ruta
    care accepta si sesiune ar putea fi declansata dintr-o pagina deschisa.
    Campul `canal` (azi doar `torqa`) e OBLIGATORIU; vezi CANALE.
    """
    if not _check_api_token():
        return jsonify({'error': 'Unauthorized'}), 401
    canal, eroare = _canal_cerut(request.form.get('canal'))
    if eroare:
        return eroare
    cale_apk, cale_meta = _cai(canal)
    f = request.files.get('apk')
    if f is None:
        return jsonify({'error': 'Lipseste fisierul (camp `apk`).'}), 400

    cod = (request.form.get('versionCode') or '').strip()
    nume = (request.form.get('versionName') or '').strip()
    if not cod.isdigit():
        return jsonify({'error': 'versionCode trebuie sa fie un numar.'}), 400
    if not re.fullmatch(r'[0-9A-Za-z.\-_]{1,40}', nume or ''):
        return jsonify({'error': 'versionName invalid.'}), 400

    os.makedirs(DIR_APP, exist_ok=True)
    tmp = cale_apk + '.nou'
    f.save(tmp)
    marime = os.path.getsize(tmp)
    try:
        with open(tmp, 'rb') as fh:
            if fh.read(2) != MAGIC_ZIP:
                raise ValueError('nu e un APK (lipseste semnatura zip)')
        if marime > MAX_APK:
            raise ValueError(f'prea mare ({marime // 1024 // 1024} MB)')
        h = hashlib.sha256()
        with open(tmp, 'rb') as fh:
            for bloc in iter(lambda: fh.read(1 << 20), b''):
                h.update(bloc)
    except ValueError as e:
        os.remove(tmp)
        return jsonify({'error': str(e)}), 400

    # Inlocuirea e ULTIMUL pas: pana aici, aplicatia veche ramane descarcabila.
    os.replace(tmp, cale_apk)
    meta = {
        'versionCode': int(cod),
        'versionName': nume,
        'size': marime,
        'sha256': h.hexdigest(),
        'at': datetime.now().isoformat(timespec='seconds'),
        'notes': (request.form.get('notes') or '').strip()[:500],
    }
    with open(cale_meta, 'w', encoding='utf-8') as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2)
    logger.info('App update [%s]: urcat %s (%s), %d KB', canal, nume, cod, marime // 1024)
    return jsonify({'ok': True, **meta})


@app_update_bp.route('/api/app/version', methods=['GET'])
@login_required
def app_version():
    """Ce versiune e disponibila. Aplicatia o compara cu a ei, la pornire.
    `?canal=torqa` e obligatoriu."""
    canal, eroare = _canal_cerut(request.args.get('canal'))
    if eroare:
        return eroare
    m = _meta(canal)
    if not m or not os.path.isfile(_cai(canal)[0]):
        return jsonify({'disponibil': False})
    return jsonify({'disponibil': True, **m})


@app_update_bp.route('/api/app/apk', methods=['GET'])
@login_required
def app_apk():
    """Fisierul propriu-zis. Numele include versiunea, ca sa se vada in
    descarcari CE s-a luat — un „pif.apk" peste altul nu spune nimic.
    `?canal=torqa` (obligatoriu) da APK-ul Torqa (`torqa-<versionName>.apk`)."""
    canal, eroare = _canal_cerut(request.args.get('canal'))
    if eroare:
        return eroare
    cale_apk = _cai(canal)[0]
    m = _meta(canal) or {}
    if not os.path.isfile(cale_apk):
        return jsonify({'error': 'Niciun APK urcat.'}), 404
    return send_file(
        cale_apk,
        mimetype='application/vnd.android.package-archive',
        as_attachment=True,
        download_name='%s-%s.apk' % (CANALE[canal][2], m.get('versionName') or 'latest'),
        conditional=True,
    )


# ============ BUNDLE WEB (actualizare OTA) ============
#
# DE CE. O reparatie de interfata nu cere APK: aplicatia isi poate schimba singura fisierele
# web (pluginul `@capawesome/capacitor-live-update` din Torqa). Livrarea urca aici zip-ul
# build-ului web al aplicatiei Android (`dist/browser`, `index.html` la radacina), iar
# aplicatia il descarca la pornire si la revenire, fara dialog de instalare.
#
# COMPATIBILITATEA cu carcasa nativa: `minNative` e versionCode-ul primului APK pe care merge
# bundle-ul (ultimul APK cu cod nativ schimbat). Un telefon cu APK mai vechi nu-l aplica: ii
# trebuie intai APK-ul. Dupa un APK nou, pluginul revine singur la fisierele din APK.
#
# DESCARCAREA nu poate trimite antetul Authorization (pluginul primeste doar un URL), deci
# `GET /api/app/bundle` (sesiune sau token) da un URL semnat cu cheia aplicatiei, valabil
# BUNDLE_URL_TTL secunde, legat de canal si de sha256-ul bundle-ului: altul nu se poate cere cu el.

BUNDLE_FISIERE = {'torqa': ('torqa-bundle.zip', 'torqa-bundle-meta.json')}
MAX_BUNDLE = 80 * 1024 * 1024
BUNDLE_URL_TTL = 15 * 60


def _cai_bundle(canal):
    zip_, meta = BUNDLE_FISIERE[canal]
    return os.path.join(DIR_APP, zip_), os.path.join(DIR_APP, meta)


def _meta_bundle(canal):
    try:
        with open(_cai_bundle(canal)[1], encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _semnatura_bundle(canal, sha, exp):
    from flask import current_app
    import hmac
    cheie = current_app.secret_key
    if isinstance(cheie, str):
        cheie = cheie.encode('utf-8')
    return hmac.new(cheie, ('bundle:%s:%s:%d' % (canal, sha, exp)).encode('ascii'), hashlib.sha256).hexdigest()


@app_update_bp.route('/api/app/upload-bundle', methods=['POST'])
def app_upload_bundle():
    """Urca bundle-ul web al aplicatiei. Doar tokenul de masina (prefixul `/api/app/upload` din
    DEVICE_TOKEN_DENIED il refuza dispozitivului). Campuri: canal, versionCode, versionName,
    minNative, fisierul `bundle` (zip cu `index.html` la radacina)."""
    import zipfile
    if not _check_api_token():
        return jsonify({'error': 'Unauthorized'}), 401
    canal, eroare = _canal_cerut(request.form.get('canal'))
    if eroare:
        return eroare
    f = request.files.get('bundle')
    if f is None:
        return jsonify({'error': 'Lipseste fisierul (camp `bundle`).'}), 400
    cod = (request.form.get('versionCode') or '').strip()
    minim = (request.form.get('minNative') or '').strip()
    nume = (request.form.get('versionName') or '').strip()
    if not cod.isdigit() or not minim.isdigit():
        return jsonify({'error': 'versionCode si minNative trebuie sa fie numere.'}), 400
    if not re.fullmatch(r'[0-9A-Za-z.\-_]{1,40}', nume or ''):
        return jsonify({'error': 'versionName invalid.'}), 400

    cale_zip, cale_meta = _cai_bundle(canal)
    os.makedirs(DIR_APP, exist_ok=True)
    tmp = cale_zip + '.nou'
    f.save(tmp)
    marime = os.path.getsize(tmp)
    try:
        if marime > MAX_BUNDLE:
            raise ValueError(f'prea mare ({marime // 1024 // 1024} MB)')
        try:
            with zipfile.ZipFile(tmp) as zf:
                if 'index.html' not in zf.namelist():
                    raise ValueError('zip-ul nu are index.html la radacina')
        except zipfile.BadZipFile:
            raise ValueError('nu e un zip')
        h = hashlib.sha256()
        with open(tmp, 'rb') as fh:
            for bloc in iter(lambda: fh.read(1 << 20), b''):
                h.update(bloc)
    except ValueError as e:
        os.remove(tmp)
        return jsonify({'error': str(e)}), 400

    os.replace(tmp, cale_zip)
    meta = {
        'versionCode': int(cod),
        'versionName': nume,
        'minNative': int(minim),
        'size': marime,
        'sha256': h.hexdigest(),
        'at': datetime.now().isoformat(timespec='seconds'),
    }
    with open(cale_meta, 'w', encoding='utf-8') as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2)
    logger.info('App bundle [%s]: urcat %s (%s, minNative %s), %d KB', canal, nume, cod, minim, marime // 1024)
    return jsonify({'ok': True, **meta})


@app_update_bp.route('/api/app/bundle', methods=['GET'])
@login_required
def app_bundle():
    """Bundle-ul web disponibil, cu URL-ul semnat de descarcare. `?canal=torqa` obligatoriu."""
    canal, eroare = _canal_cerut(request.args.get('canal'))
    if eroare:
        return eroare
    m = _meta_bundle(canal)
    if not m or not os.path.isfile(_cai_bundle(canal)[0]):
        return jsonify({'disponibil': False})
    exp = int(time.time()) + BUNDLE_URL_TTL
    url = '/api/app/bundle.zip?canal=%s&exp=%d&sig=%s' % (canal, exp, _semnatura_bundle(canal, m['sha256'], exp))
    return jsonify({'disponibil': True, **m, 'url': url})


@app_update_bp.route('/api/app/bundle.zip', methods=['GET'])
def app_bundle_zip():
    """Zip-ul bundle-ului, doar cu semnatura data de `GET /api/app/bundle` (fara sesiune)."""
    import hmac
    # Semnatura e credentialul: lipsa ei, una gresita sau expirata dau 401, ca orice ruta de API
    # fara login (garda din teste/test_retragere.py). Abia cu ea valida conteaza restul.
    canal = _canal(request.args.get('canal') or '')
    exp = request.args.get('exp', '')
    sig = request.args.get('sig', '')
    m = _meta_bundle(canal) if canal else None
    if (not m or not exp.isdigit() or not time.time() <= int(exp) <= time.time() + BUNDLE_URL_TTL + 60
            or not hmac.compare_digest(sig, _semnatura_bundle(canal, m['sha256'], int(exp)))):
        return jsonify({'error': 'Unauthorized'}), 401
    cale_zip = _cai_bundle(canal)[0]
    if not os.path.isfile(cale_zip):
        return jsonify({'error': 'Niciun bundle urcat.'}), 404
    return send_file(cale_zip, mimetype='application/zip', as_attachment=False, conditional=True,
                     max_age=0)


# ============ LACATUL PUBLICARII ============
#
# DE CE. Torqa o publica mai multe masini (PC-ul de job, IONPC, serverul), ca una oprita sa nu tina publicarea
# in loc. Fiecare intreaba inainte de urcare ce versiune e pe server, dar intre intrebare si urcare alta poate
# raspunde la fel: pe 2026-12-19, `19.1.0-torqa.2876` s-a urcat de doua ori, la 31 s, iar prima masina a
# raportat eroare, fiindca nu mai gasea pe server fisierele ei. Verificarea si urcarea se fac acum cu lacatul
# luat: cine il gaseste ocupat asteapta, apoi vede versiunea deja publicata si nu mai urca.
#
# E un lacat CU TERMEN: o masina care cade cu el luat nu le opreste pe celelalte, il pierde dupa LACAT_DURATA.
# Rutele de urcare nu-l cer: o urcare de mana ramane posibila.

LACAT_DURATA = 15 * 60                          # cat `curl --max-time` al unei urcari din kitul Torqa (900 s)
_RE_CINE = re.compile(r'[0-9A-Za-z._\-]{1,80}')


def _cale_lacat(canal):
    return os.path.join(DIR_APP, canal + '-lacat.json')


def _citeste_lacat(cale):
    """Lacatul de pe disc sau None. Un fisier stricat nu tine pe nimeni."""
    try:
        with open(cale, encoding='utf-8') as fh:
            m = json.load(fh)
        return {'cine': str(m['cine']), 'versionName': str(m['versionName']), 'expira': float(m['expira'])}
    except (OSError, ValueError, KeyError, TypeError):
        return None


@app_update_bp.route('/api/app/upload-lacat', methods=['POST'])
def app_upload_lacat():
    """Ia sau elibereaza lacatul publicarii. Doar tokenul de masina (prefixul `/api/app/upload` din
    DEVICE_TOKEN_DENIED il refuza dispozitivului). Campuri: `canal`, `actiune` (`ia` | `elibereaza`), `cine`
    (numele rularii, unic), `versionName` (ce publica, pentru cine asteapta).

    `ia`: 200 cand e liber, expirat sau deja al lui `cine` (atunci termenul se reia); 409 cu detinatorul si
    `expira_in` (secunde) cand il tine altul. `elibereaza`: doar al lui `cine`; altfel `eliberat: false`."""
    if not _check_api_token():
        return jsonify({'error': 'Unauthorized'}), 401
    canal, eroare = _canal_cerut(request.form.get('canal'))
    if eroare:
        return eroare
    actiune = request.form.get('actiune') or ''
    cine = request.form.get('cine') or ''
    nume = request.form.get('versionName') or ''
    if actiune not in ('ia', 'elibereaza'):
        return jsonify({'error': 'actiune trebuie sa fie `ia` sau `elibereaza`.'}), 400
    if not _RE_CINE.fullmatch(cine):
        return jsonify({'error': 'cine invalid (litere, cifre, `.`, `_`, `-`; cel mult 80).'}), 400
    if nume and not re.fullmatch(r'[0-9A-Za-z.\-_]{1,40}', nume):
        return jsonify({'error': 'versionName invalid.'}), 400

    os.makedirs(DIR_APP, exist_ok=True)
    cale = _cale_lacat(canal)
    with blocare_fisier(cale + '.blocare'):
        m = _citeste_lacat(cale)
        if actiune == 'elibereaza':
            al_lui = m is not None and m['cine'] == cine
            if al_lui:
                os.remove(cale)
                logger.info('Lacat publicare [%s]: eliberat de %s', canal, cine)
            return jsonify({'ok': True, 'eliberat': al_lui})
        acum = time.time()
        if m is not None and m['cine'] != cine and m['expira'] > acum:
            logger.info('Lacat publicare [%s]: %s asteapta dupa %s', canal, cine, m['cine'])
            return jsonify({'ok': False, 'cine': m['cine'], 'versionName': m['versionName'],
                            'expira_in': int(m['expira'] - acum) + 1}), 409
        tmp = cale + '.nou'
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump({'cine': cine, 'versionName': nume, 'expira': acum + LACAT_DURATA}, fh)
        os.replace(tmp, cale)
        logger.info('Lacat publicare [%s]: luat de %s pentru %s', canal, cine, nume or '?')
        return jsonify({'ok': True, 'cine': cine, 'versionName': nume, 'expira_in': LACAT_DURATA})
