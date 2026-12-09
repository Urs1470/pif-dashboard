# 2026-12-09 — Clasa fiecarui rand din fir, calculata de server (`/api/asistent` v1.21)

Ce se schimba pentru Ion: pagina Work din Torqa nu mai primeste in „Needs you” tot ce posteaza asistentul. Serverul spune, pe fiecare alerta, info si rezultat, daca e o
decizie (Ion hotaraste), o aprobare (ceva ireversibil sau care pleaca la altii), o treaba doar de mana (autentificare, bani) sau un jurnal pe care Torq il inchide singur.
Regula lui Ion din 2026-12-09: Work tine doar deciziile adevarate si aprobarile; restul e jurnal; Ion e intrebat cand o actiune iese din reguli sau cand aceeasi problema
pica a doua oara. Aditiv: APK-ul instalat ignora cheile noi.

## Decizii

1. **Calculul sta pe server, in `blueprints/clase_randuri.py`** (functii pure, fara import din proiect, ca `asistent_loc.py`). `GET /api/asistent` pune pe fiecare mesaj
   `alerta|info|rezultat` cheile `clasa`, `cheie` si `repetari` (chatul, brieful, raspunsurile nu primesc nimic) si pe fiecare item din `registru.items[]` cheia `clasa`.
   Nimic nu se stocheaza: fara schema, fara migrare. Tabelul claselor de baza e in antetul si in `clasa_de_baza`/`_dupa_item` din modul, intr-un singur loc.
2. **Escaladarea**: o problema de baza `jurnal` care apare a doua oara in 7 zile (fereastra se numara pana la `ts`-ul mesajului, inclusiv el, nu pana „acum”) ridica
   cel mai nou mesaj al cheii la `decizie` cu `escaladat: true`; cele mai vechi raman `jurnal`. Ion e intrebat o data, nu de N ori. Doua picari la 8 zile nu se escaladeaza.
   Nu se escaladeaza anunturile si mementourile, care revin fara sa fie o cadere (`CHEI_FARA_ESCALADARE`): limita contului Max (`limita:`), taskurile Torqa
   (`item:torqa:`, reluate cand le trece termenul, iar „restant” e oricum decizie), notele din inbox (`item:vault:`) si rapoartele de noapte (`noapte:`).
   Pe firul real din 2026-12-09 (100 de mesaje), alertele raman 4 decizii din 12: `claude-rc.service` (a doua cadere), `vault-mcp-ziua.service` (a treia),
   ANRE restant si Retragere deconturi restant.
3. **Vederea partiala (`?dupa=`) da aceleasi clase ca raspunsul complet**: clasele se socotesc pe fereastra intreaga de 100 (aceeasi pe care o citeste ruta), nu pe
   delta; fereastra se mai citeste o data doar cand delta are un mesaj care primeste clasa. Consecinta pentru client: cand un mesaj nou escaladeaza, mesajul vechi al
   aceleiasi chei trece din `decizie` in `jurnal`, dar nu e in delta; clientul il reciteste cu un GET complet sau recalculeaza local din `cheie`.
4. **`clasa` si `cheie` explicite**: `POST /api/asistent/fir` (cu `cine: asistent`, doar la `alerta|info|rezultat`) le primeste si le pastreaza in documentul mesajului
   (`clasa` una din `decizie|aprobare|mana|jurnal`, `cheie` text de 1-120 de caractere fara caractere de control); valoarea gresita da 400 cu calea campului, nimic scris.
   Ce poarta documentul bate tabelul, fiecare camp separat; o valoare gresita deja stocata se ignora. Escaladarea se aplica si unui `jurnal` explicit.
5. **Ce nu e acoperit**: evenimentul SSE `mesaj` (`GET /api/asistent/evenimente`) nu poarta clasele (un mesaj singur nu are fereastra pentru `repetari`); clientul
   le ia din `GET /api/asistent`.
