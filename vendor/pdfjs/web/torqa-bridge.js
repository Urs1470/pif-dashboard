// Adaos Torqa (nu face parte din pdf.js; vezi README-ul din vendor/pdfjs): puntea postMessage dintre viewer si aplicatie.
// Protocolul (v1) e descris in Torqa, docs/torqa/vault-pdf-bridge.md. Fara `?bridge=1` sau cu un `po` care nu e in lista de
// mai jos, scriptul nu face nimic: viewerul ramane cel obisnuit si nu trimite niciun mesaj.
//
// Ce iese si ce intra:
// - iese doar catre `po` (originea paginii-parinte, cea verificata mai jos); nimic din text-ul documentului, doar numere si
//   `query`-ul pe care l-a trimis chiar aplicatia;
// - intra doar de la `window.parent`, cu `event.origin === po`, cu `source: 'torqa-pdf'` si `v: 1`; orice altceva se ignora;
// - raspunsurile la comenzi merg la `event.origin` al comenzii (aceeasi origine ca `po`).

const ORIGINI_PERMISE = ['https://localhost', 'capacitor://localhost'];
const SURSA = 'torqa-pdf';
const VERSIUNE = 1;
const QUERY_MAX = 500;
const PRAG_TAP_PX = 8;
const TAP_MAX_MS = 500;
const DEBOUNCE_TAP_MS = 250;
const POLL_MS = 200;
const POLL_MAX_MS = 120000;
const MESAJE_EROARE = {
  load: 'The PDF could not be loaded.',
  password: 'The PDF is password protected.',
  invalid: 'Invalid or corrupted PDF file.',
  missing: 'Missing PDF file.',
};
// FindState din pdf.js 6.5.438 (viewer.mjs, pdf_find_controller): 0 gasit, 1 negasit, 2 trecut prin capat, 3 in curs.
const STARI_CAUTARE = ['found', 'not-found', 'wrapped', 'pending'];

// Codul HTTP dintr-o eroare de incarcare pdf.js ("Unexpected server response (503) while retrieving PDF ..."): doar cifrele ies,
// niciodata textul (contine URL-ul semnat). Torqa decide dupa el: 503 conversie ocupata (reincearca), 502/504/413 conversie
// esuata (originalul se descarca), 403 link expirat (cere altul).
function statusHttp(motiv) {
  const m = /server response \((\d{3})\)/i.exec(String(motiv ?? ''));
  const cod = m ? Number(m[1]) : 0;
  return cod >= 400 && cod <= 599 ? cod : null;
}

function origineParinte() {
  const params = new URLSearchParams(window.location.search);
  if (params.get('bridge') !== '1' || window.parent === window) {
    return null;
  }
  // `po` se potriveste exact, ca text, cu o origine din lista sau cu originea viewerului; nu se normalizeaza prin URL
  // (`new URL('capacitor://localhost').origin` e "null", iar `https://localhost/` sau `https://evil.com@localhost` ar trece drept ceva apropiat)
  const po = params.get('po') || '';
  if (po === '' || po === 'null') {
    return null;
  }
  return ORIGINI_PERMISE.includes(po) || po === window.location.origin ? po : null;
}

async function porneste(po) {
  const app = window.PDFViewerApplication;
  if (!app) {
    return;
  }
  await app.initializedPromise;
  const bus = app.eventBus;
  document.documentElement.classList.add('torqaBridge');

  const trimite = (mesaj, tinta = po) => {
    try {
      window.parent.postMessage({ source: SURSA, v: VERSIUNE, ...mesaj }, tinta);
    } catch {
      // parintele a disparut: nu e nimic de facut
    }
  };

  // ---- pagina si pregatirea ----
  let gata = false;
  let paginaTrimisa = 0;
  let cadruPagina = 0;
  const pagini = () => app.pagesCount || app.pdfViewer?.pagesCount || 0;
  const trimitePagina = () => {
    cadruPagina = 0;
    if (!gata || app.page === paginaTrimisa) {
      return;
    }
    paginaTrimisa = app.page;
    trimite({ type: 'page-changed', page: app.page, pages: pagini() });
  };
  const pregatit = () => {
    gata = true;
    paginaTrimisa = app.page;
    trimite({ type: 'ready', pages: pagini(), page: app.page });
  };
  bus.on('pagesinit', pregatit);
  bus.on('pagechanging', () => {
    if (gata && !cadruPagina) {
      cadruPagina = requestAnimationFrame(trimitePagina);
    }
  });
  if (app.pdfDocument && pagini() > 0) {
    pregatit();
  }

  // ---- erori ----
  const eroare = (code, status = null) =>
    trimite(status ? { type: 'error', code, status, message: MESAJE_EROARE[code] } : { type: 'error', code, message: MESAJE_EROARE[code] });
  bus.on('documenterror', evt => {
    // dupa `reason` (textul exceptiei), nu dupa `message`: acela e localizat; textul trimis e fix, ca un URL semnat sa nu iasa
    const motiv = String(evt?.reason ?? '');
    // pdf.js: InvalidPDFException "Invalid PDF structure."; 404 la fisier = "Unexpected server response (404) ..."
    eroare(/^Invalid PDF/i.test(motiv) ? 'invalid' : /^Missing PDF|server response \(404\)/i.test(motiv) ? 'missing' : 'load', statusHttp(motiv));
  });
  const parola = app.passwordPrompt;
  if (parola && typeof parola.open === 'function') {
    const deschide = parola.open.bind(parola);
    parola.open = (...args) => {
      eroare('password');
      return deschide(...args);
    };
  }

  // ---- cautarea ----
  let activ = false;
  let interogare = '';
  let idCautare;
  let numar = { current: 0, total: 0 };
  let stare = 3;
  let asteptaPending = false;
  let serie = 0;
  let serieTrimisa = -1;
  let cadruRezultat = 0;
  let ultimulRezultat = '';
  let sondaj = 0;

  const controler = () => app.findController;
  const terminata = () => {
    const fc = controler();
    const n = pagini();
    const potriviri = fc?._pageMatches;
    if (!fc || fc._dirtyMatch || !potriviri || !n || potriviri.length !== n) {
      return false;
    }
    for (let i = 0; i < n; i++) {
      if (!potriviri[i]) {
        return false;
      }
    }
    return true;
  };
  const trimiteRezultat = () => {
    cadruRezultat = 0;
    if (!activ) {
      return;
    }
    const mesaj = {
      type: 'find-result',
      query: interogare,
      current: numar.current,
      total: numar.total,
      state: terminata() ? STARI_CAUTARE[stare] ?? 'found' : 'pending',
    };
    if (idCautare !== undefined) {
      mesaj.id = idCautare;
    }
    // aceeasi stare nu se trimite de doua ori (evenimentele pdf.js si sondajul de final se pot suprapune)
    const cheie = JSON.stringify(mesaj);
    if (cheie !== ultimulRezultat) {
      ultimulRezultat = cheie;
      trimite(mesaj);
    }
  };
  const programeazaRezultat = () => {
    if (!cadruRezultat) {
      cadruRezultat = setTimeout(trimiteRezultat, 50);
    }
  };
  const trimitePaginile = () => {
    if (serieTrimisa === serie) {
      return;
    }
    serieTrimisa = serie;
    const potriviri = controler()._pageMatches;
    const lista = [];
    for (let i = 0; i < potriviri.length; i++) {
      if (potriviri[i]?.length) {
        lista.push({ page: i + 1, count: potriviri[i].length });
      }
    }
    trimite({ type: 'find-pages', query: interogare, pages: lista });
  };
  const opresteSondaj = () => {
    clearInterval(sondaj);
    sondaj = 0;
  };
  const urmareste = () => {
    if (sondaj) {
      return;
    }
    const start = Date.now();
    sondaj = setInterval(() => {
      if (!activ || Date.now() - start > POLL_MAX_MS) {
        opresteSondaj();
      } else if (terminata()) {
        opresteSondaj();
        clearTimeout(cadruRezultat);
        trimiteRezultat();
        trimitePaginile();
      }
    }, POLL_MS);
  };
  bus.on('updatefindmatchescount', evt => {
    if (activ && evt?.matchesCount) {
      numar = { current: evt.matchesCount.current | 0, total: evt.matchesCount.total | 0 };
      programeazaRezultat();
    }
  });
  bus.on('updatefindcontrolstate', evt => {
    if (!evt) {
      return;
    }
    if (evt.state === 3) {
      // o cautare noua pornita de pdf.js (ex. `#search=` din URL) nu trece prin comenzile de mai jos
      if (!asteptaPending) {
        serie++;
        idCautare = undefined;
      }
      asteptaPending = false;
      activ = true;
    }
    if (!activ) {
      return;
    }
    if (typeof evt.rawQuery === 'string') {
      interogare = evt.rawQuery;
    }
    stare = evt.state;
    if (evt.matchesCount) {
      numar = { current: evt.matchesCount.current | 0, total: evt.matchesCount.total | 0 };
    }
    programeazaRezultat();
    urmareste();
  });

  const cautare = msg => {
    const query = typeof msg.query === 'string' ? msg.query.slice(0, QUERY_MAX) : '';
    if (!query.trim()) {
      return inchideCautarea(msg);
    }
    const directie = msg.direction === 'next' || msg.direction === 'prev' ? msg.direction : null;
    const repeta = directie !== null && query === interogare && !!controler();
    if (!repeta) {
      serie++;
    }
    interogare = query;
    idCautare = typeof msg.id === 'string' ? msg.id : undefined;
    ultimulRezultat = '';
    activ = true;
    asteptaPending = true;
    bus.dispatch('find', {
      source: window,
      type: repeta ? 'again' : '',
      query,
      caseSensitive: msg.caseSensitive === true,
      entireWord: false,
      highlightAll: msg.highlightAll !== false,
      findPrevious: repeta && directie === 'prev',
      matchDiacritics: true,
      phraseSearch: msg.phrase !== false,
    });
  };
  const inchideCautarea = msg => {
    activ = false;
    interogare = '';
    numar = { current: 0, total: 0 };
    opresteSondaj();
    clearTimeout(cadruRezultat);
    cadruRezultat = 0;
    ultimulRezultat = '';
    bus.dispatch('findbarclose', { source: window });
    const mesaj = { type: 'find-result', query: '', current: 0, total: 0, state: 'found' };
    if (typeof msg?.id === 'string') {
      mesaj.id = msg.id;
    }
    trimite(mesaj);
  };

  // ---- comenzile aplicatiei ----
  const comenzi = {
    ping(msg, tinta) {
      trimite({ type: 'pong', id: msg.id }, tinta);
    },
    find: cautare,
    'find-clear': inchideCautarea,
    goto(msg) {
      const n = pagini();
      const cerut = Math.trunc(Number(msg.page));
      if (!n || !Number.isFinite(cerut)) {
        return;
      }
      const tinta = Math.min(Math.max(cerut, 1), n);
      if (tinta === app.page) {
        paginaTrimisa = 0;
        trimitePagina();
      } else {
        app.page = tinta;
      }
    },
    fit(msg) {
      if (msg.mode === 'page-width' || msg.mode === 'page-fit') {
        app.pdfViewer.currentScaleValue = msg.mode;
      }
    },
  };
  window.addEventListener('message', event => {
    if (event.source !== window.parent || event.origin !== po) {
      return;
    }
    const msg = event.data;
    if (!msg || typeof msg !== 'object' || msg.source !== SURSA || msg.v !== VERSIUNE) {
      return;
    }
    const comanda = Object.hasOwn(comenzi, msg.type) ? comenzi[msg.type] : null;
    if (comanda) {
      comanda(msg, event.origin);
    }
  });

  // ---- atingerea paginii ----
  const zona = document.getElementById('viewerContainer');
  let apasari = new Map();
  let multiplu = false;
  let intarziere = 0;
  zona?.addEventListener('pointerdown', e => {
    if (apasari.size === 0) {
      multiplu = false;
    } else {
      multiplu = true;
    }
    apasari.set(e.pointerId, { x: e.clientX, y: e.clientY, t: e.timeStamp });
  });
  zona?.addEventListener('pointercancel', e => {
    apasari.delete(e.pointerId);
    multiplu = true;
  });
  zona?.addEventListener('pointerup', e => {
    const inceput = apasari.get(e.pointerId);
    apasari.delete(e.pointerId);
    if (!inceput || multiplu || !gata) {
      return;
    }
    const mutare = Math.hypot(e.clientX - inceput.x, e.clientY - inceput.y);
    const selectie = window.getSelection();
    const pePagina = e.target instanceof Element && !e.target.closest('a, button, input, select, textarea');
    if (mutare >= PRAG_TAP_PX || e.timeStamp - inceput.t > TAP_MAX_MS || (selectie && !selectie.isCollapsed) || !pePagina) {
      return;
    }
    if (intarziere) {
      // al doilea tap in fereastra de 250 ms e un dublu-tap (zoom): nu comuta barele nici o data
      clearTimeout(intarziere);
      intarziere = 0;
      return;
    }
    const cadru = zona.getBoundingClientRect();
    const frac = (v, dim) => (dim > 0 ? Math.round(Math.min(Math.max(v, 0), 1) * 1000) / 1000 : 0);
    const x = frac((e.clientX - cadru.left) / cadru.width, cadru.width);
    const y = frac((e.clientY - cadru.top) / cadru.height, cadru.height);
    intarziere = setTimeout(() => {
      intarziere = 0;
      trimite({ type: 'tap', page: app.page, x, y });
    }, DEBOUNCE_TAP_MS);
  });
}

const parinte = origineParinte();
if (parinte) {
  porneste(parinte);
}
