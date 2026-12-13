// Adaos Torqa (nu face parte din pdf.js; vezi README-ul din vendor/pdfjs): puntea postMessage dintre viewer si aplicatie.
// Protocolul (v1) e descris in Torqa, docs/torqa/vault-pdf-bridge.md. Fara `?bridge=1` sau cu un `po` care nu e in lista de
// mai jos, scriptul nu face nimic: viewerul ramane cel obisnuit si nu trimite niciun mesaj.
//
// Ce iese si ce intra:
// - iese doar catre `po` (originea paginii-parinte, cea verificata mai jos): numere, `query`-ul pe care l-a trimis chiar
//   aplicatia si, in `find-pages`, cate un fragment scurt din fiecare pagina cu potriviri (cel mult FRAGMENT_MAX caractere,
//   cel mult PAGINI_CU_FRAGMENT pagini), ca foaia de pagini din aplicatie sa arate unde e termenul;
// - intra doar de la `window.parent`, cu `event.origin === po`, cu `source: 'torqa-pdf'` si `v: 1`; orice altceva se ignora;
// - raspunsurile la comenzi merg la `event.origin` al comenzii (aceeasi origine ca `po`);
// - `key`: doar Esc, Ctrl/Cmd+F si Ctrl/Cmd+J apasate in PDF (tasta si modificatorii, nimic din pagina).
// - `error` cu `code: 'engine'`: pdf.js n-a pornit in acest browser (motor prea vechi); nimic din pagina.

const ORIGINI_PERMISE = ['https://localhost', 'capacitor://localhost'];
const FRAGMENT_MAX = 120;
const PAGINI_CU_FRAGMENT = 200;

// Forma de cautare: litere mici, fara diacritice (NFD fara semnele combinate), spatiile comprimate. Pastreaza lungimea
// pe caracter din textul comprimat, ca pozitia gasita aici sa fie si pozitia din fragmentul trimis.
function pliaza(t) {
  return t.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
}

// O interogare „cod” se cauta ca intreg cuvant: fara spatii, cel mult 16 caractere, si fie cu o cifra (F07801, p0640, SS1),
// fie numai cu majuscule (STO, PROFINET). Altfel STO gaseste si „customer”, iar F0780 gaseste F07801. Cuvintele obisnuite
// (overcurrent, rampa) raman cautare in interiorul cuvintelor, ca pana acum.
function pareCod(q) {
  const t = String(q ?? '').trim();
  return t.length > 0 && t.length <= 16 && !/\s/.test(t) && (/\d/.test(t) || (/\p{Lu}/u.test(t) && !/\p{Ll}/u.test(t)));
}

// Fragmentul din jurul primei potriviri a lui `q` in `text` (textul paginii, din pdf.js): {snippet, start, length}, cu
// `start`/`length` in fragment, ca aplicatia sa ingroase termenul; null daca termenul nu se gaseste in forma pliata.
// Cu `intreg`, potrivirea trebuie sa fie cuvant intreg (nicio litera sau cifra lipita la capete), ca la cautarea pdf.js.
function fragment(text, q, intreg = false) {
  const curat = String(text ?? '').replace(/\s+/g, ' ').trim();
  const cautat = pliaza(String(q ?? '').replace(/\s+/g, ' ').trim());
  if (!curat || !cautat) {
    return null;
  }
  // pozitiile se cauta in textul pliat caracter cu caracter (fiecare caracter pliat separat), ca indexul sa ramana al textului
  const pliat = Array.from(curat, c => pliaza(c).charAt(0) || c).join('');
  const literaLaPozitia = k => k >= 0 && k < pliat.length && /[\p{L}\p{N}]/u.test(pliat[k]);
  let i = pliat.indexOf(cautat);
  while (intreg && i >= 0 && (literaLaPozitia(i - 1) || literaLaPozitia(i + cautat.length))) {
    i = pliat.indexOf(cautat, i + 1);
  }
  if (i < 0) {
    return null;
  }
  const inainte = 40;
  let a = Math.max(0, i - inainte);
  let b = Math.min(curat.length, a + FRAGMENT_MAX);
  if (b - a < FRAGMENT_MAX) {
    a = Math.max(0, b - FRAGMENT_MAX);
  }
  if (a > 0) {
    const sp = curat.indexOf(' ', a);
    if (sp > 0 && sp < i) {
      a = sp + 1;
    }
  }
  if (b < curat.length) {
    const sp = curat.lastIndexOf(' ', b);
    if (sp > i + cautat.length) {
      b = sp;
    }
  }
  const pre = a > 0 ? '…' : '';
  const post = b < curat.length ? '…' : '';
  return { snippet: pre + curat.slice(a, b) + post, start: pre.length + (i - a), length: cautat.length };
}
const SURSA = 'torqa-pdf';
const VERSIUNE = 1;
const QUERY_MAX = 500;
const PRAG_TAP_PX = 8;
const TAP_MAX_MS = 500;
const DEBOUNCE_TAP_MS = 250;
// Dublu-tap pe telefon: din potrivirea pe latime (textul unui manual A4 are ~6-7 px pe un ecran de 370 px) la 2,2x in jurul
// degetului (~14 px, cat textul aplicatiei), iar inca un dublu-tap inapoi la latimea paginii (2026-12-06, poarta UI).
const ZOOM_DUBLU_TAP = 2.2;
const POLL_MS = 200;
// Cel mai mare spatiu de la capatul documentului pe care il accepta `end-space` (px): barele Torqa plus zona sigura a ecranului.
const SPATIU_FINAL_MAX_PX = 600;
const POLL_MAX_MS = 120000;
const MESAJE_EROARE = {
  load: 'The PDF could not be loaded.',
  password: 'The PDF is password protected.',
  invalid: 'Invalid or corrupted PDF file.',
  missing: 'Missing PDF file.',
  engine: 'This browser cannot run the PDF viewer.',
};
// O eroare necaptata inainte ca pdf.js sa porneasca, urmata de atata timp fara pornire, inseamna un motor prea vechi.
const PORNIRE_MAX_MS = 8000;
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

// Spatiul cerut de Torqa la capatul documentului (`end-space`): un numar de px intre 0 si SPATIU_FINAL_MAX_PX, rotunjit; altfel nimic.
function spatiuFinal(px) {
  if (typeof px !== 'number' || !Number.isFinite(px)) {
    return null;
  }
  const n = Math.round(px);
  return n >= 0 && n <= SPATIU_FINAL_MAX_PX ? n : null;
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

// Singura iesire a scriptului: catre parinte, cu tinta explicita (`po` sau originea unei comenzi verificate).
function posteaza(mesaj, tinta) {
  try {
    window.parent.postMessage({ source: SURSA, v: VERSIUNE, ...mesaj }, tinta);
  } catch {
    // parintele a disparut: nu e nimic de facut
  }
}

async function porneste(po) {
  const app = window.PDFViewerApplication;
  if (!app) {
    return;
  }
  await app.initializedPromise;
  const bus = app.eventBus;
  document.documentElement.classList.add('torqaBridge');

  const trimite = (mesaj, tinta = po) => posteaza(mesaj, tinta);

  // zoomul din gest (ciupit, Ctrl+rotita) si cel animat (butoane, dublu-tap): vezi `zoomNeted`
  let scaraAnuntata = 0;
  const neted = zoomNeted(app, scara => {
    const rotunda = Math.round(scara * 100) / 100;
    if (gata && rotunda !== scaraAnuntata) {
      scaraAnuntata = rotunda;
      trimite({ type: 'scale-changed', scale: rotunda, fit: false });
    }
  });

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
  faraSortareaTextului(bus);
  bus.on('pagesinit', pregatit);
  // scara, pentru butoanele de zoom ale panoului de pe desktop: `fit` spune ca e o potrivire (page-width, page-fit, auto), nu un
  // zoom ales (2026-12-06)
  bus.on('scalechanging', e => {
    if (gata && Number.isFinite(e.scale)) {
      scaraAnuntata = Math.round(e.scale * 100) / 100;
      trimite({ type: 'scale-changed', scale: Math.round(e.scale * 100) / 100, fit: typeof e.presetValue === 'string' });
    }
  });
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
    // pagina potrivirii selectate (1..n): pdf.js raporteaza in `page-changed` pagina cea mai vizibila, iar pe telefon doua
    // pagini scurte impart ecranul, deci pagina potrivirii poate fi alta decat cea raportata
    const selectata = controler()?.selected;
    if (numar.total > 0 && selectata && selectata.pageIdx >= 0) {
      mesaj.page = selectata.pageIdx + 1;
    }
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
    const fc = controler();
    const potriviri = fc._pageMatches;
    const continut = fc._pageContents || [];
    const lista = [];
    for (let i = 0; i < potriviri.length; i++) {
      if (potriviri[i]?.length) {
        const rand = { page: i + 1, count: potriviri[i].length };
        if (lista.length < PAGINI_CU_FRAGMENT) {
          const f = fragment(continut[i], interogare, fc.state?.entireWord === true);
          if (f) {
            Object.assign(rand, f);
          }
        }
        lista.push(rand);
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
  // `#search=` din URL (Torqa deschide un rezultat la pagina lui cu termenul marcat): pdf.js porneste cautarea cu
  // entireWord:false (onFindFromUrlHash); pentru un cod o repetam ca intreg cuvant, dupa a lui, cu aceleasi optiuni.
  bus.on('findfromurlhash', evt => {
    const q = Array.isArray(evt?.query) ? evt.query.join(' ') : String(evt?.query ?? '');
    if (pareCod(q)) {
      setTimeout(() => {
        bus.dispatch('find', {
          source: window,
          type: '',
          query: evt.query,
          caseSensitive: false,
          entireWord: true,
          highlightAll: true,
          findPrevious: false,
          matchDiacritics: true,
        });
      }, 0);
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
      entireWord: typeof msg.entireWord === 'boolean' ? msg.entireWord : pareCod(query),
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
      neted.incheie();
      if (tinta === app.page) {
        paginaTrimisa = 0;
        trimitePagina();
      } else {
        app.page = tinta;
      }
    },
    fit(msg) {
      if (msg.mode === 'page-width' || msg.mode === 'page-fit') {
        neted.incheie();
        app.pdfViewer.currentScaleValue = msg.mode;
      }
    },
    // butoanele - si + ale panoului: treapta urmatoare din TREPTE_ZOOM, nu pasul de x1,1 al pdf.js (din 59 % erau 6 clicuri pana la
    // 100 %, cu textul unui manual A4 de ~6 px pe drum; UI gate 2026-12-06). updateZoom cu un factor pastreaza locul citit.
    zoom(msg) {
      if (msg.steps !== 1 && msg.steps !== -1) {
        return;
      }
      neted.incheie();
      const acum = app.pdfViewer?.currentScale;
      const tinta = trepteZoom(acum, msg.steps);
      if (tinta !== null) {
        neted.anima(tinta / acum);
      }
    },
    // Pe ecranul telefonului, Torqa muta cadrul in jos sub bara de sus, iar bara degetului pluteste peste pagina: fara spatiu la
    // capat, ultima fasie a documentului (semnaturile unui PV) ramane sub marginea ecranului cat timp barele sunt sus. pdf.js are
    // deja variabila pentru padding-ul de jos al paginilor; stilul pus din script nu e oprit de CSP.
    'end-space'(msg) {
      const px = spatiuFinal(msg.px);
      if (px !== null) {
        document.documentElement.style.setProperty('--pdfViewer-padding-bottom', `${px}px`);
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

  // ---- tastele aplicatiei ----
  // Cu focusul in PDF, tastele nu ajung la Torqa (alt document, pe Android alta origine): Esc (inchide cautarea, apoi panoul),
  // Ctrl/Cmd+F (cautarea din Torqa, nu bara pdf.js, ascunsa) si Ctrl/Cmd+J (Torq) se trimit aplicatiei ca `key`. F si J nu mai
  // ajung la pdf.js si nici la browser (Ctrl+J ar deschide descarcarile); Esc ajunge si la pdf.js, ca pana acum.
  window.addEventListener(
    'keydown',
    e => {
      const mod = (e.ctrlKey || e.metaKey) && !e.altKey;
      const litera = typeof e.key === 'string' ? e.key.toLowerCase() : '';
      const esc = e.key === 'Escape' && !e.ctrlKey && !e.metaKey && !e.altKey;
      if (!esc && !(mod && (litera === 'f' || litera === 'j'))) {
        return;
      }
      if (!esc) {
        e.preventDefault();
        e.stopImmediatePropagation();
      }
      trimite({
        type: 'key',
        key: esc ? 'Escape' : litera,
        code: esc ? 'Escape' : litera === 'f' ? 'KeyF' : 'KeyJ',
        ctrlKey: e.ctrlKey,
        metaKey: e.metaKey,
        shiftKey: e.shiftKey,
      });
    },
    true,
  );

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
      // al doilea tap in fereastra de 250 ms e un dublu-tap: nu comuta barele, ci mareste (doar la atingere: pe desktop dublul
      // clic selecteaza un cuvant)
      clearTimeout(intarziere);
      intarziere = 0;
      if (e.pointerType === 'touch') {
        zoomDubluTap(app, neted, e.clientX, e.clientY);
      }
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

// Scarile pe care le dau butoanele - si + ale panoului: din potrivirea pe latime a unui A4 in panoul de 512 px (59 %) un clic duce la
// 75 %, al doilea la 100 %. O scara aflata deja pe o treapta (in 1 %) trece la vecina ei; null la capete sau la o scara care nu e un numar.
const TREPTE_ZOOM = [0.25, 0.5, 0.75, 1, 1.25, 1.5, 2, 3, 4];
function trepteZoom(acum, sens) {
  if (!Number.isFinite(acum) || acum <= 0) {
    return null;
  }
  const gasita = sens > 0 ? TREPTE_ZOOM.find(t => t > acum * 1.01) : TREPTE_ZOOM.findLast(t => t < acum * 0.99);
  return gasita ?? null;
}

// Din potrivire (page-width, page-fit, auto: valori cu nume) se mareste in jurul degetului; dintr-un zoom (ciupit sau dublu-tap,
// o valoare numerica) se revine la latimea paginii.
function zoomDubluTap(app, neted, x, y) {
  const viewer = app.pdfViewer;
  if (!viewer || !app.pdfDocument) {
    return;
  }
  neted.incheie();
  if (/^(page-width|page-fit|auto)$/.test(String(viewer.currentScaleValue))) {
    neted.anima(ZOOM_DUBLU_TAP, [x, y]);
  } else {
    viewer.currentScaleValue = 'page-width';
  }
}

// ---- stratul de text fara sortare ----
// Dupa ce deseneaza o pagina, pdf.js ii sorteaza toate bucatile de text dupa pozitia de pe ecran (`TextAccessibilityManager.enable`,
// viewer.mjs), ca un cititor de ecran sa poata lega adnotarile de textul de langa ele. Sortarea cere pozitia fiecarei bucati de zeci
// de ori (`getBoundingClientRect` in comparator): pe o pagina de manual cu ~1.500 de bucati sunt zeci de mii de citiri intr-o singura
// sarcina, 100-170 ms pe un telefon (masurat 2026-12-13), exact cand pagina apare in timpul derularii. Torqa nu foloseste legatura
// (`aria-owns`), deci managerul ramane „nepornit”: stare pe care pdf.js o trateaza deja (adnotarile asteapta, nimic nu arunca).
// Clasa nu e exportata; prototipul se ia de la prima pagina care incepe sa se deseneze, inainte ca stratul ei de text sa fie gata.
function faraSortareaTextului(bus) {
  let facut = false;
  const laDesen = evt => {
    const manager = evt?.source?._accessibilityManager;
    const proto = manager && Object.getPrototypeOf(manager);
    if (facut || !proto || typeof proto.enable !== 'function') {
      return;
    }
    facut = true;
    proto.enable = function () {};
    bus.off('pagerender', laDesen);
  };
  bus.on('pagerender', laDesen);
}

// ---- zoomul neted ----
// pdf.js schimba scara la fiecare pas al unui gest (fiecare `touchmove` al ciupitului, fiecare pas de Ctrl+rotita): fiecare pas
// rescrie dimensiunile tuturor paginilor si citeste imediat asezarea lor, deci browserul recalculeaza stilul si asezarea intregului
// document de zeci de ori pe secunda. Pe un manual de 712 pagini un pas costa 70-120 ms pe laptop si 150-275 ms pe un telefon
// (masurat 2026-12-13), adica 4-10 cadre pe secunda in loc de 60.
// Aici, cat tine gestul, scara pdf.js ramane neatinsa: `.pdfViewer` primeste doar un `transform` (translatie + scara), pe care
// il deseneaza placa video din imaginea deja randata, fara stil si fara asezare. Scara adevarata se pune o singura data, la
// sfarsitul gestului, iar pagina se redeseneaza clar atunci (pdf.js oricum redesena abia la 400 ms dupa ultimul pas).
// Se inlocuiesc doar `updateZoom` si `touchPinchEndCallback` ale lui PDFViewerApplication (pe ele le cheama `onWheel` si
// `touchPinchCallback` din viewer.mjs); fisierele pdf.js raman neatinse. Se reverifica la fiecare versiune de pdf.js.
const SCARA_MIN = 0.1;
const SCARA_MAX = 25;
// Ctrl+rotita nu are un „sfarsit”: gestul se incheie dupa atata liniste
const LINISTE_ROTITA_MS = 140;
// redesenarea clara dupa gest: imediat (pdf.js astepta 400 ms dupa fiecare pas, ca sa nu redeseneze in timpul gestului)
const INTARZIERE_DESEN_MS = 30;
const ANIMATIE_MS = 180;

function zoomNeted(app, laScara) {
  const pdfViewer = app.pdfViewer;
  const strat = pdfViewer?.viewer;
  const cutie = pdfViewer?.container;
  const nimic = { incheie() {}, anima() {} };
  if (!strat || !cutie || typeof app.updateZoom !== 'function') {
    return nimic;
  }
  const faraMiscare = window.matchMedia?.('(prefers-reduced-motion: reduce)');
  // Starea gestului, in coordonatele continutului cutiei (punctul de pe ecran minus coltul cutiei plus derularea): un punct y al
  // asezarii de dinaintea gestului se vede la f * y + T.
  let g = null;
  let cadru = 0;
  let ceas = 0;
  let atingere = false;

  const picteaza = () => {
    cadru = 0;
    if (!g) {
      return;
    }
    // `transform-origin` e coltul stratului (vo), deci translatia CSS e T - vo * (1 - f)
    const x = g.tx - g.vx * (1 - g.f);
    const y = g.ty - g.vy * (1 - g.f);
    strat.style.transform = `translate(${x}px, ${y}px) scale(${g.f})`;
    laScara(g.scara * g.f);
  };
  const porneste = () => {
    const r = cutie.getBoundingClientRect();
    g = { f: 1, tx: 0, ty: 0, scara: pdfViewer.currentScale, cx: r.left + cutie.clientLeft, cy: r.top + cutie.clientTop, vx: strat.offsetLeft, vy: strat.offsetTop };
    strat.style.transformOrigin = '0 0';
    strat.style.willChange = 'transform';
  };
  const pas = (k, origine, pan) => {
    if (!g) {
      porneste();
    }
    const tinta = Math.min(Math.max(g.scara * g.f * k, SCARA_MIN), SCARA_MAX);
    k = tinta / (g.scara * g.f);
    const ox = (Array.isArray(origine) ? origine[0] : g.cx + cutie.clientWidth / 2) - g.cx + cutie.scrollLeft;
    const oy = (Array.isArray(origine) ? origine[1] : g.cy) - g.cy + cutie.scrollTop;
    g.tx = ox + k * (g.tx - ox) + (pan?.[0] ?? 0);
    g.ty = oy + k * (g.ty - oy) + (pan?.[1] ?? 0);
    g.f *= k;
  };
  const curata = () => {
    cancelAnimationFrame(cadru);
    cadru = 0;
    clearTimeout(ceas);
    ceas = 0;
    strat.style.transition = '';
    strat.style.transform = '';
    strat.style.transformOrigin = '';
    strat.style.willChange = '';
  };
  // Sfarsitul gestului: scara adevarata, o data, si derularea care lasa pe ecran exact ce arata transformarea. Pagina de
  // referinta (cea curenta) da pozitia exacta: marginile paginilor nu cresc cu scara, iar o pagina mai ingusta decat cutia e centrata.
  const incheie = () => {
    if (!g) {
      return;
    }
    const { f, tx, ty, scara } = g;
    g = null;
    atingere = false;
    curata();
    if (!app.pdfDocument || (Math.abs(f - 1) < 0.001 && Math.abs(tx) < 0.5 && Math.abs(ty) < 0.5)) {
      return;
    }
    // punctul asezarii vechi care se vede in coltul cutiei, fata de pagina de referinta
    const pagina = pdfViewer.getPageView((app.page || 1) - 1)?.div;
    const px = pagina ? pagina.offsetLeft + pagina.clientLeft : 0;
    const py = pagina ? pagina.offsetTop + pagina.clientTop : 0;
    const rx = (cutie.scrollLeft - tx) / f - px;
    const ry = (cutie.scrollTop - ty) / f - py;
    pdfViewer.updateScale({ drawingDelay: INTARZIERE_DESEN_MS, scaleFactor: f });
    const real = pdfViewer.currentScale / scara;
    const qx = pagina ? pagina.offsetLeft + pagina.clientLeft : 0;
    const qy = pagina ? pagina.offsetTop + pagina.clientTop : 0;
    cutie.scrollLeft = qx + rx * real;
    cutie.scrollTop = qy + ry * real;
  };

  // gestul: pasii lui `onWheel` si `touchPinchCallback`
  app.updateZoom = (steps, scaleFactor, origin, pan = null) => {
    if (pdfViewer.isInPresentationMode || !app.pdfDocument) {
      return;
    }
    if (g?.animat) {
      incheie();
    }
    const k = scaleFactor > 0 ? scaleFactor : steps ? 1.1 ** steps : 1;
    if (k === 1 && !pan?.[0] && !pan?.[1]) {
      return;
    }
    pas(k, origin, pan);
    if (!cadru) {
      cadru = requestAnimationFrame(picteaza);
    }
    clearTimeout(ceas);
    ceas = atingere ? 0 : setTimeout(incheie, LINISTE_ROTITA_MS);
  };
  const ciupit = app.touchPinchCallback?.bind(app);
  if (ciupit) {
    app.touchPinchCallback = (...args) => {
      atingere = true;
      clearTimeout(ceas);
      ceas = 0;
      ciupit(...args);
    };
  }
  const sfarsitCiupit = app.touchPinchEndCallback?.bind(app);
  app.touchPinchEndCallback = (...args) => {
    sfarsitCiupit?.(...args);
    incheie();
  };
  // plasa: degetele ridicate fara ca pdf.js sa anunte sfarsitul ciupitului
  const faraDegete = e => {
    if (atingere && e.touches.length < 2) {
      setTimeout(incheie, 0);
    }
  };
  window.addEventListener('touchend', faraDegete, { passive: true });
  window.addEventListener('touchcancel', faraDegete, { passive: true });

  // un pas intreg (butoanele panoului, dublu-tap): aceeasi transformare, animata, apoi scara adevarata
  const anima = (k, origine) => {
    if (!app.pdfDocument || !(k > 0) || k === 1) {
      return;
    }
    incheie();
    pas(k, origine, null);
    g.animat = true;
    if (faraMiscare?.matches) {
      incheie();
      return;
    }
    strat.style.transition = `transform ${ANIMATIE_MS}ms cubic-bezier(0.2, 0, 0, 1)`;
    // un cadru cu stratul promovat si netransformat, ca tranzitia sa aiba de unde porni
    cadru = requestAnimationFrame(() => {
      picteaza();
      ceas = setTimeout(incheie, ANIMATIE_MS + 20);
    });
  };
  return { incheie, anima };
}

// ---- pornirea care nu reuseste ----
// pdf.js 6.5.438 cere un motor recent (de ex. Map.prototype.getOrInsertComputed, absent in WebView 133): pe unul vechi
// viewer.mjs arunca la pornire, initializedPromise nu se rezolva, puntea nu raspunde nici la `ping`, iar aplicatia
// ramanea cu un viewer gri. O eroare necaptata inainte de pornire, urmata de PORNIRE_MAX_MS fara pornire, sau un viewer
// care lipseste de tot, se spune o data, ca `error` cu `code: 'engine'` (aplicatiile mai vechi ignora codul).
function pazestePornirea(po) {
  const app = window.PDFViewerApplication;
  let pornit = false;
  let spus = false;
  let ceas = 0;
  const spune = () => {
    if (pornit || spus) {
      return;
    }
    spus = true;
    posteaza({ type: 'error', code: 'engine', message: MESAJE_EROARE.engine }, po);
  };
  const laEroare = () => {
    if (!pornit && !ceas) {
      ceas = setTimeout(spune, PORNIRE_MAX_MS);
    }
  };
  if (!app || !app.initializedPromise) {
    spune();
    return;
  }
  window.addEventListener('error', laEroare);
  window.addEventListener('unhandledrejection', laEroare);
  app.initializedPromise.then(
    () => {
      pornit = true;
      clearTimeout(ceas);
      window.removeEventListener('error', laEroare);
      window.removeEventListener('unhandledrejection', laEroare);
    },
    spune,
  );
}

const parinte = origineParinte();
if (parinte) {
  pazestePornirea(parinte);
  porneste(parinte);
}
