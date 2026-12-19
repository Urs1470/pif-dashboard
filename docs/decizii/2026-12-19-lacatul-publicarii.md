# Lacătul publicării Torqa: `POST /api/app/upload-lacat` (2026-12-19)

Torqa o publică mai multe mașini (PC-ul de job, IONPC, serverul), ca una oprită să nu țină publicarea în loc. Fiecare
întreba serverul ce versiune are și apoi urca, deci două mașini puteau primi același răspuns: `19.1.0-torqa.2876` s-a
urcat de două ori, la 31 s (`logs/app.log`, 2026-12-19 14:26:37 și 14:27:08), iar prima a raportat eroare, fiindcă
`main-*.js` al ei nu se mai servea.

**Ce s-a decis.** Un lacăt cu termen pe server, pe canal: `actiune=ia|elibereaza`, `cine` (numele rulării), `versionName`.
Kitul Torqa îl ia înainte de urcare, citește versiunea cu el luat și îl ține până trece verificarea. Cine îl găsește ocupat
primește 409 cu deținătorul și `expira_in`.

- **Pe canal, nu pe commit.** Și două loturi diferite s-ar putea încăleca: cel vechi, terminat ultimul, ar da versiunea
  înapoi. Dacă un commit e deja publicat spune versiunea de pe server, citită cu lacătul luat.
- **Cu termen (15 min, cât `curl --max-time` al unei urcări).** O mașină căzută cu lacătul luat nu le oprește pe celelalte.
- **În dashboard, nu cu `flock` prin ssh.** Ambele mașini vorbesc deja cu API-ul, cu tokenul de mașină; ssh-ul din
  publicarea detașată (tunel pe PC-ul de job, altă cheie pe IONPC) ar fi fost încă un lucru care poate pica.
- **Rutele de urcare nu cer lacătul**: o urcare de mână rămâne posibilă.

Starea stă în `uploads/app/torqa-lacat.json`, fără schemă și fără migrare. Dispozitivul e refuzat prin prefixul
`/api/app/upload` din `DEVICE_TOKEN_DENIED`. Partea din kit și proba: Knowledge,
`references/decizii/2026-12-19-torqa-o-singura-publicare.md`.
