# 2026-12-13 Sursele ediției zilei se editează din Torqa

**Context.** Ion vrea să schimbe sursele știrilor din Torqa, fără să editeze fișiere. Până azi, cele 62 de feed-uri ale
„Știrile zilei” stăteau în nota din vault `references/data/stiri/metoda/Sistem_Stiri.md` § Surse, iar serverul ignora `surse`
pe șablonul sistem. Ion a aprobat macheta „Torqa · Sursele de știri” pe 2026-12-13 și a hotărât, tot atunci, să rămână doar ediția
zilei (fără fluxuri citite direct).

**Decizia.**

- Șablonul sistem `stirile-zilei` își primește sursele prin `PUT /api/stiri/sabloane/stirile-zilei` (cel mult `SURSE_SISTEM_MAX` = 150).
  Lista goală înseamnă că rulantul citește încă nota. Secțiunile rămân ale notei.
- O sursă primește trei chei opționale: `nume`, `grup` (doar ordonează lista) și `oprita` (rămâne în listă, nu se citește). Ce lipsește
  nu se scrie, deci sursele vechi nu se schimbă și nici clienții vechi. Fără coloană nouă și fără migrare: `surse` e deja JSON.
- `PUT .../rulare` primește `surse: [{valoare, ok, articole?, eroare?}]`. Serverul îl strânge în `rulare.surse`
  (`{valoare: {la, ok, articole, eroare, ultima_ok}}`), păstrat peste rulări și peste `ruleaza`. Torqa arată din el „no answer since”.
- `POST /api/stiri/surse/verifica` deschide o adresă înainte să intre ca sursă: feed, pagină (cu feed-ul pe care îl numește), nu
  răspunde, reddit (doar numele). Garda: doar gazde publice, verificată la fiecare redirectare, 10 s, 2 MB.

**Riscuri.** Rămâne o fereastră de DNS rebinding între rezolvare și conectare; ruta cere login și are un singur utilizator.
Un client vechi care face `PUT` cu sursele fără cheile noi le-ar șterge; azi doar Torqa scrie surse.
