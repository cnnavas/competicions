# CN Navàs · Competicions

Visor de resultats en directe per a les famílies: llegeix els PDF oficials de la FCN
(Splash Meet Manager) i marca els nedadors del CN Navàs.

- `index.html` — la pàgina (tot en un fitxer, sense llibreries)
- `sw.js`, `manifest.json` — perquè s'instal·li i s'obri sense xarxa
- `config.json` — el club i la llista de competicions de la temporada (les que tenen `"activa": true` es llegeixen)
- `scripts/parser.py` — passa el text d'un PDF de Splash a dades
- `scripts/actualitza.py` — baixa només els PDF que han canviat i genera `dades/competicions.json` (índex)
  i `dades/<id>/resultats.json` per a cada competició
- `.github/workflows/resultats.yml` — el robot (pestanya Actions › Run workflow)
- `dades/marques.json` — millors marques del club, per mostrar «MMP» i la diferència
  (format: `{"COGNOMS, Nom": {"100 Esquena": "1:06.10"}}`)

## Afegir una competició
A `config.json`, dins `competicions`, copia un bloc i canvia:
- `id`: curt i sense espais (`ds-reis-2027`); és també l'adreça: cnnavas.github.io/competicions/#ds-reis-2027
- `nom`, `lloc`, `inici` (AAAA-MM-DD)
- `pagina`: la pàgina de la competició a natacio.cat (el robot hi troba la carpeta dels PDF), o bé
  `url_base`: la carpeta (`https://competicions.natacio.cat/2027/CCHJ2627/`, `https://live.swimrankings.net/49914/`), o bé
  `fitxers`: llista de PDF solts (p. ex. els resultats complets de la RFEN)
- `inici` i `fi` (AAAA-MM-DD) i `"activa": "auto"`: el robot la llegeix sol del dia abans de l'inici al dia després del final.
  `true` la llegeix sempre (útil per carregar una competició ja passada), `false` mai. Les dades es queden i es poden consultar.

Provar en local: `python3 scripts/actualitza.py` i obrir `index.html` amb un servidor (`python3 -m http.server`).
