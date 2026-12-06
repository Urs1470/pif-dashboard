# 2026-12-06 Take over primește și tokenul de mașină (403 `doar_ion` scos)

Pe 2026-12-06, dimineața, Ion a apăsat Take over pe telefon ca să se logheze pe Vinted în browserul lui Torq.
`POST /api/asistent/calculator/preluare` a răspuns 403 `doar_ion`. Torqa de pe telefon trimite tokenul de
mașină (`PIF_API_TOKEN`, scope `full`), iar regula 2 a contractului P6 („conducătorul nu poate porni singur o
preluare”, `2026-11-22-asistent-in-torqa.md`, secțiunea v1.12, „Acces”) refuza exact tokenul acesta pe cele trei
rute de scriere. Ion a ales explicit „Slăbește regula” (mesajul m_03d085 din firul asistentului). Că telefonul
trimite tokenul `full` e spusa lui Ion din task, neverificată în build-ul Torqa.

- **Ce face.** Decoratorul `_doar_ion` din `blueprints/calculator.py` a plecat de pe `POST …/preluare`,
  `…/preluare/bilet` și `…/predare`. Rutele cer doar `login_required`: sesiunea (cu CSRF), tokenul de dispozitiv
  și tokenul de mașină trec. Fără autentificare sau cu un Bearer greșit răspunsul rămâne 401. Codul de eroare
  `doar_ion` nu mai există.
- **`via` pe linia „I logged in…”.** Cu tokenul de mașină, `predare` cu `gata` scrie `via: masina`, la fel ca
  `POST /api/asistent/fir` (`asistent.py`, `via = 'sesiune' … 'dispozitiv' … 'masina'`). Înainte, `via` putea fi
  doar `sesiune` sau `dispozitiv`, fiindcă mașina nu ajungea până acolo. Niciun consumator nu filtrează după
  `via`: în `tools/` din Knowledge, codul fără teste nu citește cheia (grep, 2026-12-06).
- **Ce se pierde.** Regula 2 nu se mai impune pe server: orice deținător al tokenului de mașină (conducătorul,
  veghea, coada) poate porni, reînnoi biletul sau închide o preluare. Riscul rămas e mic. Nicio unealtă a
  conducătorului nu cheamă aceste rute: `grep "calculator/preluare|calculator/predare"` în `tools/` din Knowledge
  nu găsește niciun apelant. Izolarea lui Torq de pagină nu mai e un scop din 2026-11-30, când Ion i-a lăsat
  drepturile depline (`calculator.preluare_permisa`, docstring), deci conducătorul conduce oricum browserul prin
  proxy. O preluare pornită din greșeală blochează uneltele de browser ale lui Torq (503 de la proxy) cel mult
  15 minute (`EXPIRA_PRELUARE_S`), apoi se închide singură, cu întrebarea „Shall I go on?”.
- **Alternativa neleasă.** Torqa de pe telefon ar putea purta tokenul de dispozitiv (`PIF_DEVICE_TOKEN`), care
  trecea și înainte. Tokenul de dispozitiv are însă restricțiile lui (`utils.device_token_denied`; `CLAUDE.md`, rândul
  `PIF_DEVICE_TOKEN`: fără restore, backup, admin, deploy, upload APK, calendarul Outlook, lista de excluderi din vault). Ion a ales slăbirea regulii, nu schimbarea tokenului.
- **Întoarcerea.** `git revert` pe commitul acestei decizii readuce decoratorul și testele lui. Are sens doar după
  ce Torqa de pe telefon trimite tokenul de dispozitiv; altfel Take over se strică din nou.

Testele: `teste/test_calculator.py`, 71 de teste (2 înlocuite, 4 noi): `full` preia (201), cere bilet (201) și
predă (200), vede 409 `deja_activ` pe o preluare deschisă de pe dispozitiv, scrie `via: masina` la `gata`, niciun
token valid nu mai primește 403 `doar_ion`, iar un Bearer greșit primește 401 pe toate cele trei rute. Pe codul
dinainte, cele 4 teste noi pică.
