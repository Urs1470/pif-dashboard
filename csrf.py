"""Lightweight CSRF protection for the JSON API (Torqa web and the pages the server renders).

Strategy: double-submit cookie.
- On every authenticated response, a CSRF token is set in a readable cookie (`csrf_token`).
- JS reads the cookie and sends it back in the `X-CSRF-Token` header.
- The server validates that the header matches the session's token.
- State-changing methods (POST/PUT/DELETE/PATCH) are protected.
- Safe methods (GET/HEAD/OPTIONS) are exempt.
- Requests carrying a VALID Bearer token (machines, Torqa on the phone) are exempt: no ambient cookie.
  An invalid Bearer does not exempt anything: the request is checked as if the header were absent.
- The webhook endpoint is exempt (uses HMAC auth instead).
"""
import os
import hmac
import hashlib

from flask import request, session, abort, g

# Singura exceptie pe cale: webhook-ul de deploy, care se apara cu HMAC. (Pana pe 2026-10-03 mai era
# una pe endpoint, `push.push_action`, pentru actiunile din notificarea push trimise de service
# worker; push-ul a plecat si exceptia odata cu el.)
_EXEMPT_PREFIXES = ('/webhook/',)
_SAFE_METHODS = frozenset(('GET', 'HEAD', 'OPTIONS'))
# Raspunsurile de fisier ale cititorului de vault (`blueprints/vault.py`) nu poarta cookie nou: un `Set-Cookie` pe fiecare raspuns
# 206 de PDF ar fi zgomot pe cererile Range ale pdf.js (sesiunea nu se rescrie pe ele, vezi `SesiuneFaraStatice`).
_FARA_COOKIE_CSRF = ('/vault-file/', '/pdfjs/', '/katex/', '/mermaid/')


def _generate_token():
    raw = os.urandom(32)
    secret = session.get('_csrf_secret')
    if not secret:
        secret = os.urandom(32).hex()
        session['_csrf_secret'] = secret
    return hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()


def _get_or_refresh_token():
    token = session.get('_csrf_token')
    if not token:
        token = _generate_token()
        session['_csrf_token'] = token
    return token


def init_csrf(app):
    """Register before/after hooks on the Flask app."""

    @app.after_request
    def _set_csrf_cookie(response):
        if 'authenticated' in session and not request.path.startswith(_FARA_COOKIE_CSRF):
            token = _get_or_refresh_token()
            response.set_cookie(
                'csrf_token',
                token,
                httponly=False,
                samesite='Lax',
                secure=not app.debug,
                path='/',
            )
        return response

    @app.before_request
    def _check_csrf():
        if request.method in _SAFE_METHODS:
            return
        for prefix in _EXEMPT_PREFIXES:
            if request.path.startswith(prefix):
                return
        # Cererile cu un Bearer VALID (masini, Torqa pe telefon) sunt masina-la-masina: nu au cookie
        # ambiant, deci nu au ce CSRF sa fie. Conteaza tokenul valid, nu prezenta antetului: un
        # `Authorization: Bearer <orice>` pus de un atacator pe o cerere cu sesiunea victimei nu
        # trebuie sa scuteasca cererea. Un Bearer gresit (sau tokenul de dispozitiv pe o ruta
        # interzisa lui) cade pe verificarea de mai jos, ca o cerere fara antet.
        if getattr(g, 'api_token_auth', False):
            return
        if request.headers.get('Authorization', '').startswith('Bearer '):
            from utils import _check_api_token
            if _check_api_token():
                return
        if 'authenticated' not in session:
            return
        expected = session.get('_csrf_token')
        provided = request.headers.get('X-CSRF-Token', '')
        if not expected or not hmac.compare_digest(expected.encode('utf-8'), provided.encode('utf-8')):
            abort(403)
