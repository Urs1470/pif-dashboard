"""CORS ingust: doar fluxul de evenimente al asistentului, doar pentru WebView-ul aplicatiei Torqa.

Aplicatia Android (Capacitor) ruleaza pe originea `https://localhost` si citeste `GET /api/asistent/evenimente` cu
`fetch`-ul original al WebView-ului (CapacitorHttp ar astepta tot corpul, deci un flux nu ar ajunge niciodata). Cererea
e cross-origin si fara raspunsul de mai jos browserul o refuza inainte sa citeasca ceva. Restul API-ului nu se schimba:
Torqa web e pe acelasi origin, iar celelalte cereri ale aplicatiei trec prin CapacitorHttp (nativ, fara CORS).

Regulile (decizia 2026-11-29-cors-evenimente.md):
- doar caile din `CAI`, doar originile din `ORIGINI` (potrivire exacta, nu prefix, nu `null`);
- `Vary: Origin` pe fiecare raspuns al acestor cai, ca un cache sa nu dea raspunsul unei origini alteia;
- niciun `Access-Control-Allow-Credentials`: aplicatia trimite Bearer, nu cookie;
- preflight-ul (`OPTIONS` cu `Origin` permis si `Access-Control-Request-Method: GET`) primeste 204 fara autentificare si
  inaintea limitei de cereri: nu poarta nicio informatie, iar un 429 fara antete CORS ar arata aplicatiei o eroare de retea;
- raspunsurile de eroare (401, 429) poarta si ele antetele, ca aplicatia sa le vada statusul (401 o opreste din reincercat);
- orice alta cale, origine sau metoda: nicio schimbare.
"""
from flask import g, request, Response

ORIGINI = frozenset(('https://localhost', 'capacitor://localhost'))
CAI = frozenset(('/api/asistent/evenimente',))
METODA = 'GET'
ANTETE_CERUTE = 'Authorization, X-Torqa, Last-Event-ID, If-None-Match'
ANTETE_EXPUSE = 'ETag'
VALABILITATE_PREFLIGHT_S = 600


def _origine_permisa():
    """Originea cererii daca e pe o cale CORS si e una dintre cele permise; altfel None."""
    if request.path not in CAI:
        return None
    origine = request.headers.get('Origin')
    return origine if origine in ORIGINI else None


def init_cors(app):
    """Inregistreaza raspunsul la preflight (inaintea oricarui alt before_request) si antetele de pe raspuns."""

    @app.before_request
    def _preflight():
        if request.method != 'OPTIONS' or _origine_permisa() is None:
            return
        if request.headers.get('Access-Control-Request-Method') != METODA:
            return
        g.cors_preflight = True
        raspuns = Response(status=204)
        raspuns.headers['Access-Control-Allow-Methods'] = METODA
        raspuns.headers['Access-Control-Allow-Headers'] = ANTETE_CERUTE
        raspuns.headers['Access-Control-Max-Age'] = str(VALABILITATE_PREFLIGHT_S)
        return raspuns

    @app.after_request
    def _antete_cors(raspuns):
        if request.path not in CAI:
            return raspuns
        raspuns.vary.add('Origin')
        origine = _origine_permisa()
        # doar raspunsul la GET si preflight-ul de mai sus: un OPTIONS oarecare sau un POST nu primeste nimic
        if origine is not None and (request.method == METODA or getattr(g, 'cors_preflight', False)):
            raspuns.headers['Access-Control-Allow-Origin'] = origine
            raspuns.headers['Access-Control-Expose-Headers'] = ANTETE_EXPUSE
        return raspuns
