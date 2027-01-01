"""Descarrega els PDF de les competicions actives de config.json i genera:
  dades/competicions.json            índex per a la pàgina (totes les competicions)
  dades/<id>/resultats.json          resultats i llistes de sortida de cada competició

Ús:
  python3 scripts/actualitza.py                      # una passada
  python3 scripts/actualitza.py --minuts 300 --push  # repeteix i publica (GitHub Actions)

Cada competició de config.json pot indicar:
  "pagina":   la pàgina de natacio.cat  → el robot hi busca la carpeta de competicions.natacio.cat
  "url_base": la carpeta amb ResultList_N.pdf / StartList_N.pdf (FCN, live.swimrankings.net…)
  "fitxers":  una llista de PDF solts (p. ex. el PDF de resultats complets de la RFEN)
Només baixa un PDF si ha canviat (ETag / Last-Modified), per no carregar les webs de les federacions.
"""
import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import urllib.parse
import unicodedata

sys.path.insert(0, os.path.dirname(__file__))
from parser import parse  # noqa: E402
import fonts      # v19: competicions properes i carpetes noves de swimrankings
try:
    import telegram  # v12: avisos al canal del club
except Exception:  # pragma: no cover
    telegram = None
try:
    import marques   # v13: MMP a partir de Temps › RESULTATS
except Exception:  # pragma: no cover
    marques = None


def desa_resultats(c, club):
    """ajunta + marca les MMP (si tenim les marques de Temps) + desa."""
    res = ajunta(c, club)
    cami = os.path.join(DADES, c['id'], 'resultats.json')
    if not res.get('events'):                      # v22: sense cap llista encara → no publiquem un resultats.json buit
        if os.path.exists(cami) and not load(cami, {}).get('events'):
            os.remove(cami)
        return
    try:                                           # v44: nedadors del club amb la selecció (al «club» hi surt la federació)
        import seleccions
        n = seleccions.aplica(res, club)
        if n:
            print(f'  {n} files de selecció → {club.get("nom")}')
    except Exception as e:
        print('  ! seleccions', e)
    if marques:
        try:
            n = len(marques.marca(res, c, club))
            if n:
                print(f'  {n} MMP')
        except Exception as e:
            print('  ! mmp', e)
    save(os.path.join(DADES, c['id'], 'resultats.json'), res)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DADES = os.path.join(ROOT, 'dades')
UA = 'CN-Navas-resultats/1.0 (+https://cnnavas.github.io/competicions)'
BUIT_SEGUIT = 30  # quan hi ha 30 números de prova seguits sense cap PDF, deixem de buscar més amunt


def load(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, path)


def fetch(url, st):
    """Bytes si el fitxer és nou o ha canviat; None si no hi és o no ha canviat."""
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    if st.get('etag'):
        req.add_header('If-None-Match', st['etag'])
    if st.get('mod'):
        req.add_header('If-Modified-Since', st['mod'])
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            st['etag'], st['mod'], st['missing'] = r.headers.get('ETag'), r.headers.get('Last-Modified'), 0
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code == 304:
            st['missing'] = 0
            return None
        if e.code in (403, 404):
            st['missing'] = st.get('missing', 0) + 1
            return None
        raise


def pdf_to_text(data):
    with tempfile.NamedTemporaryFile(suffix='.pdf') as f:
        f.write(data)
        f.flush()
        return subprocess.run(['pdftotext', '-layout', '-enc', 'UTF-8', f.name, '-'],
                              capture_output=True, check=True).stdout.decode('utf-8', 'replace')


def troba_carpeta(pagina):
    """A partir de la pàgina de natacio.cat, troba la carpeta de competicions.natacio.cat."""
    req = urllib.request.Request(pagina, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=25) as r:
        html = r.read().decode('utf-8', 'replace')
    m = re.search(r'https?://(?:competicions\.natacio\.cat/\d{4}|campeonatos\.rfen\.es/\d{2}-\d{2})/[A-Za-z0-9_\-]+/', html)
    return m.group(0) if m else None


def llegeix(comp, nom, url, estat, carpeta):
    st = estat.setdefault(nom, {})
    try:
        data = fetch(url, st)
        st.pop('err', None)
    except Exception as e:  # xarxa: ja ho tornarem a provar
        print('  !', nom, e)
        st['err'] = True
        return False
    if data is None:
        return False
    kind = 'entry' if re.search(r'entry|inscri', nom, re.I) else 'start' if re.search(r'start|sortid|salida', nom, re.I) else 'results'
    try:
        meet, evs = parse(pdf_to_text(data), kind=kind, file=url)
    except Exception as e:                         # v48d: un fitxer trencat o a mig penjar no atura la resta
        print('  !', nom, 'no es pot llegir:', type(e).__name__)
        st['err'] = True
        st.pop('etag', None); st.pop('mod', None)  # es tornarà a provar
        return False
    save(os.path.join(carpeta, 'parts', re.sub(r'[^\w.-]', '_', nom) + '.json'), {'meet': meet, 'events': evs})
    print('  ✓', nom, sum(len(g['rows']) for e in evs for g in e['groups']), 'files')
    return True


# v38: PDF amb tots els resultats de la competició (quan l'organització el penja, la competició s'ha acabat)
TOTALS_RE = re.compile(r'result\w*[\s_-]*(complet|total|tots|all|final|globa)|resultats?[\s_-]+(complets|totals|finals)|ResultList_?All|ResultsBook|resum[\s_-]+resultats', re.I)
ENLLAC_RE = re.compile(r'previsi|horari|horario|cronograma|programa|sportity', re.I)


PUNTS_RE = re.compile(r'(Puntuaci[oó]_?Equips[^/"\']*|BestPerformance[^/"\']*|[^/"\']*Rudolf[^/"\']*)\.pdf$', re.I)
RUDOLF_RE = re.compile(r'^\s*(\d+)\s+(.+?)\s+((?:19|20)\d{2})\s+(.+?)\s+((?:\d+:)?\d+\.\d{2})\s+(\d+m\s.*?)\s+(\d+)\s+[\d.,]+\s*$')
EQUIP_RE = re.compile(r'^\s*(\d+)\s+\S+\s+(.+?)\s{2,}([\d.,]+)\s*$')


def es_club(nom, club):
    n = re.sub(r'[^a-z]', '', nom.lower().replace('à', 'a'))
    return any(re.sub(r'[^a-z]', '', b.lower().replace('à', 'a')) in n for b in club.get('buscar', []))


def llegeix_punts(urls, club, carpeta):
    """v11: puntuació per equips i RudolFCN (PDF de la FCN). Es desa el top 3 i tot el que és del club."""
    out = {}
    for u in urls:
        try:
            req = urllib.request.Request(u, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=25) as r:
                txt = pdf_to_text(r.read())
        except Exception as e:
            print('  ! punts', u, e)
            continue
        if re.search(r'BestPerformance|Rudolf', u, re.I):
            sexe, rud = None, {'M': [], 'F': []}
            for l in txt.splitlines():
                if re.match(r'^\s*Masculí\b', l): sexe = 'M'; continue
                if re.match(r'^\s*Femen', l): sexe = 'F'; continue
                m = RUDOLF_RE.match(l)
                if m and sexe:
                    x = {'pos': int(m[1]), 'nom': m[2].strip(), 'any': m[3], 'club': m[4].strip(), 'temps': m[5], 'prova': re.sub(r'\s+', ' ', m[6]).strip(), 'punts': int(m[7])}
                    if x['pos'] <= 3 or es_club(x['club'], club):
                        if not any(y['pos'] == x['pos'] and y['nom'] == x['nom'] for y in rud[sexe]):
                            rud[sexe].append(x)
            out['rudolf'] = rud
        else:
            eq = []
            for l in txt.splitlines():
                m = EQUIP_RE.match(l)
                if m and not re.search(r'desembre|puntuaci|campionat', l, re.I):
                    eq.append({'pos': int(m[1]), 'club': m[2].strip(), 'punts': float(m[3].replace('.', '').replace(',', '.'))})
            if eq:
                out['equips'] = {'total': max(x['pos'] for x in eq), 'llista': [x for x in eq if x['pos'] <= 3 or es_club(x['club'], club)]}
    abans = load(os.path.join(carpeta, 'punts.json'), None)
    if not out or out == abans:
        return False
    save(os.path.join(carpeta, 'punts.json'), out)
    return True


def busca_enllacos(comp, carpeta, club=None):
    """v10: busca a la pàgina de la competició (FCN / RFEN) enllaços a la previsió horària, l'horari o Sportity."""
    trobats, punts, totals, pdfs = [], [], [], []
    for pag in [comp.get('url_base'), comp.get('pagina')]:
        if not pag:
            continue
        try:
            req = urllib.request.Request(pag, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=25) as r:
                html = r.read().decode('utf-8', 'replace')
        except Exception as e:
            print('  ! enllaços', pag, e)
            continue
        for href, txt in re.findall(r'<a\b[^>]*href=["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', html, re.I | re.S):
            t = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', txt)).strip()
            if href.lower().endswith('.pdf') and (TOTALS_RE.search(href) or TOTALS_RE.search(t)) and not PUNTS_RE.search(href):
                tu = urllib.parse.urljoin(pag, href)
                if tu not in totals:
                    totals.append(tu)
                continue
            if PUNTS_RE.search(href):
                pu = urllib.parse.urljoin(pag, href)
                if pu not in punts:
                    punts.append(pu)
                continue
            if href.lower().endswith('.pdf') and re.search(r'sortid|start|inscri|entry|result', href + ' ' + t, re.I) and \
                    not re.search(r'(Result|Start|Entry)List_\d', href):        # v48c: llistes amb nom propi (p. ex. llst_sortides_ds_bnj.pdf)
                pu = urllib.parse.urljoin(pag, href)
                if pu not in pdfs:
                    pdfs.append(pu)
                continue
            if ENLLAC_RE.search(t) or ENLLAC_RE.search(href):
                u = urllib.parse.urljoin(pag, href)
                if u.startswith('https://') and not any(x['u'] == u for x in trobats):
                    trobats.append({'t': (t or u.rsplit('/', 1)[-1])[:60], 'u': u})
    trobats = trobats[:8]
    canvi = llegeix_punts(punts, club or {}, carpeta) if punts else False
    if pdfs and pdfs != load(os.path.join(carpeta, 'llistes.json'), None):
        save(os.path.join(carpeta, 'llistes.json'), pdfs)
        print('  ✓ llistes:', ', '.join(u.rsplit('/', 1)[-1] for u in pdfs))
        canvi = True
    if totals and totals != load(os.path.join(carpeta, 'totals.json'), None):
        save(os.path.join(carpeta, 'totals.json'), totals)
        print('  ✓ resultats complets:', ', '.join(totals))
        canvi = True
    abans = load(os.path.join(carpeta, 'enllacos.json'), None)
    if trobats == abans:
        return canvi
    save(os.path.join(carpeta, 'enllacos.json'), trobats)
    return True


def passada(comp, estat, ronda, club=None):
    carpeta = os.path.join(DADES, comp['id'])
    canvis = 0
    if ronda % 20 == 0:                                   # a la primera ronda i cada ~20 (uns 10 min) es tornen a buscar
        canvis += busca_enllacos(comp, carpeta, club)
    if not comp.get('url_base') and comp.get('pagina'):
        try:
            comp['url_base'] = troba_carpeta(comp['pagina'])
            print('  carpeta trobada:', comp['url_base'])
        except Exception as e:
            print('  ! no trobo la carpeta a', comp['pagina'], e)
    if comp.get('url_base'):
        base = comp['url_base'].rstrip('/') + '/'
        buit, n = 0, 0
        while buit < BUIT_SEGUIT and n < comp.get('proves', 200):
            n += 1
            algun = False
            for nom in (f'ResultList_{n}', f'ResultList_{n}F', f'StartList_{n}', f'StartList_{n}F', f'EntryList_{n}'):
                st = estat.setdefault(nom, {})
                if st.get('missing') and ronda % 3:      # el que no existeix es torna a mirar cada 3 rondes
                    continue
                canvis += llegeix(comp, nom, base + nom + '.pdf', estat, carpeta)
                algun = algun or not (st.get('missing') or st.get('err'))
            buit = 0 if algun else buit + 1
    tots = load(os.path.join(carpeta, 'totals.json'), []) or []
    for url in tots:                               # v38: el PDF amb tots els resultats completa les proves que no en tenien
        if llegeix(comp, 'Totals_' + re.sub(r'[^\w.-]', '_', url.rsplit('/', 1)[-1].removesuffix('.pdf')), url, estat, carpeta):
            canvis += 1
            save(os.path.join(carpeta, 'acabada.json'), {'per': 'resultats complets', 'url': url, 'quan': dt.datetime.now().isoformat(timespec='seconds')})
    if comp.get('url_base'):                       # v41: PDF de progressió (els penja l'organització en acabar)
        canvis += llegeix_progressio(comp, comp['url_base'].rstrip('/') + '/', estat, carpeta)
    for url in comp.get('fitxers', []):
        canvis += llegeix(comp, url.rsplit('/', 1)[-1].removesuffix('.pdf'), url, estat, carpeta)
    canvis += docs_fcn(comp, estat, carpeta)
    llistes = load(os.path.join(carpeta, 'llistes.json'), []) or []
    if llistes:                                    # v48c: de cada tipus, només la versió més nova (p. ex. _v20261230)
        tipus = lambda u: 'start' if re.search(r'sortid|start', u, re.I) else 'entry' if re.search(r'inscri|entry', u, re.I) else 'results'
        darrera = {}
        for u in sorted(llistes):
            darrera[(tipus(u), re.sub(r'_?v?\d{8}.*$', '', u.rsplit('/', 1)[-1]))] = u
        for u in darrera.values():
            canvis += llegeix(comp, 'Llista_' + re.sub(r'[^\w.-]', '_', u.rsplit('/', 1)[-1].removesuffix('.pdf')), u, estat, carpeta)
    return canvis


def docs_fcn(comp, estat, carpeta):
    """v48: llistats que la FCN penja a la convocatòria (inscrits, sortides, resultats) → com els PDF de la web de resultats.
    Si ja hi ha els definitius, els provisionals no es llegeixen."""
    docs = (load(os.path.join(carpeta, 'ranquing.json'), {}) or {}).get('docs') or []
    tria = [d for d in docs if re.search(r'inscrits|sortides|resultats', d.get('nom', ''), re.I)]
    defin = {d.get('cat') for d in tria if re.search(r'definitiu', d['nom'], re.I)}
    canvis = 0
    for d in tria:
        if re.search(r'provisional', d['nom'], re.I) and d.get('cat') in defin:
            continue
        nom = 'FCN_' + re.sub(r'[^\w]+', '_', f"{d['nom']}_{d.get('cat', '')}").strip('_')
        if re.search(r'sortides', d['nom'], re.I):
            nom += '_StartList'
        canvis += llegeix(comp, nom, d['u'], estat, carpeta)
    return canvis


def llegeix_progressio(comp, base, estat, carpeta):
    """ProgressionDetails.pdf i ProgressionSummary.pdf → dades/<id>/progressio.json. Quan hi són, la competició s'ha acabat."""
    import progressio
    pg = load(os.path.join(carpeta, 'progressio.json'), {}) or {}
    canvi = False
    for nom, clau, fn in (('ProgressionDetails', 'detall', progressio.detall), ('ProgressionSummary', 'sumari', progressio.sumari)):
        st = estat.setdefault(nom, {})
        if st.get('missing') and st['missing'] > 2 and int(time.time()) % 600 > 30:
            continue                                   # mentre no hi és, es mira de tant en tant
        try:
            data = fetch(base + nom + '.pdf', st)
        except Exception as e:
            print('  !', nom, e)
            continue
        if not data:
            continue
        with tempfile.NamedTemporaryFile(suffix='.pdf') as f:
            f.write(data)
            f.flush()
            txt = subprocess.run(['pdftotext', '-layout', '-enc', 'UTF-8', f.name, '-'], capture_output=True).stdout.decode('utf-8', 'replace')
        pg[clau] = fn(txt)
        canvi = True
        print(f'  ✓ {nom}: {len(pg[clau])} línies')
    if canvi:
        save(os.path.join(carpeta, 'progressio.json'), pg)
        if pg.get('detall'):
            save(os.path.join(carpeta, 'acabada.json'), {'per': 'resum de progressió', 'quan': dt.datetime.now().isoformat(timespec='seconds')})
    return 1 if canvi else 0


def ajunta(comp, club):
    """Totes les parts d'una competició → un sol resultats.json ordenat per prova."""
    carpeta = os.path.join(DADES, comp['id'], 'parts')
    meet, events = {}, {}
    for fn in sorted(os.listdir(carpeta)) if os.path.isdir(carpeta) else []:
        part = load(os.path.join(carpeta, fn), {})
        meet = meet or part.get('meet', {})
        for e in part.get('events', []):
            key = e['num'] + ('F' if e['final'] else '')
            dest = events.setdefault(key, {k: e.get(k) for k in ('num', 'final', 'gender', 'distance', 'style', 'relay', 'legs', 'title')})
            info = {'date': e['date'], 'hour': e['hour'], 'groups': e['groups'], 'pdf': e['file']}
            if e['kind'] == 'start':
                dest['start'] = info
            elif e['kind'] == 'entry':
                dest['entry'] = info
            else:
                dest['results'] = dict(info, provisional=e['provisional'])
    ordre = sorted(events.values(), key=lambda e: (int(e['num']), e['final']))
    try:                                           # v48: llistes sense hora (p. ex. benjamins de la FCN) → hora de la previsió horària
        hores, finals = {}, set()
        for d in (load(os.path.join(DADES, comp['id'], 'ranquing.json'), {}) or {}).get('docs') or []:
            for ss in ((d.get('previsio') or {}).get('sessions') or []):
                for p in ss.get('proves') or []:
                    hores[str(p['num'])] = p['h']
                    if re.search(r'final', p.get('tipus', ''), re.I):
                        finals.add(str(p['num']))
        dia = ''
        if comp.get('inici') and comp.get('inici') == comp.get('fi', comp.get('inici')):   # v49: competició d'un sol dia → aquest dia a totes les proves
            a, m_, d_ = comp['inici'].split('-'); dia = f'{d_}/{m_}/{a}'
        for e in ordre:
            if str(e['num']) in finals and e.get('entry') and not e.get('start') and not e.get('results'):
                e.pop('entry')                     # v49: la llista d'inscrits d'una final és la de tothom: no diu qui hi nedarà
            for k in ('start', 'entry', 'results'):
                if not e.get(k):
                    continue
                if not e[k].get('hour') and hores.get(str(e['num'])):
                    e[k]['hour'] = hores[str(e['num'])]
                if dia:
                    e[k]['date'] = dia
        ordre = [e for e in ordre if e.get('start') or e.get('results') or e.get('entry')]   # sense cap llista: encara no es mostra
    except Exception as ex:
        print('  ! hores previsió', ex)
    pg = load(os.path.join(DADES, comp['id'], 'progressio.json'), None)
    if pg and pg.get('detall'):                    # v41: proves sense resultats (eliminatòries…) des del resum de progressió
        try:
            import progressio
            progressio.omple({'events': ordre}, pg['detall'])
        except Exception as e:
            print('  ! progressió', e)
    return {
        'progressio': (pg or {}).get('sumari'),
        'id': comp['id'],
        'meet': {'name': comp.get('nom') or meet.get('name', ''), 'place': comp.get('lloc') or meet.get('place', '')},
        'club': club,
        'finals': comp.get('finals'),      # p. ex. "A,B,C" (si no hi és, la pàgina ho dedueix de les finals publicades)
        'carrers': comp.get('carrers'),
        'medalles': comp.get('medalles'),
        'punts': load(os.path.join(DADES, comp['id'], 'punts.json'), None),
        'enllacos': [x for x in (comp.get('enllacos') or []) if x.get('u')] + [x for x in load(os.path.join(DADES, comp['id'], 'enllacos.json'), []) if x['u'] not in [y.get('u') for y in (comp.get('enllacos') or [])]],  # "per_any": medalles per any de naixement a les finals    # nedadors per final (si no hi és, es dedueix de les llistes de sortida)
        'updated': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'),
        'events': ordre,
    }


def _del_calendari(cfg, c):
    """v28: l'entrada del calendari del club que correspon a aquesta competició (dates que es toquen i, si n'hi ha
    més d'una, la de nom més semblant), o {}."""
    ini, fi = c.get('inici', ''), c.get('fi') or c.get('inici', '')
    paraules = lambda t: set(re.findall(r'[a-z]{4,}', unicodedata.normalize('NFKD', t.lower()).encode('ascii', 'ignore').decode()))
    pc, millor = paraules(c.get('nom', '')), (0, {})
    for k in cfg.get('calendari', []):
        if ini and k.get('inici', '9') <= fi and (k.get('fi') or k.get('inici', '')) >= ini:
            if k.get('nom') == c.get('nom'):
                return k
            n = len(pc & paraules(k.get('nom', '')))
            if n > millor[0]:
                millor = (n, k)
    return millor[1]


def _fitxa(cfg, c, k=None):
    """v28: la fitxa de la competició (piscina, carrers, relleus, accés, marques vàlides, inscripció, normativa)."""
    k = k if k is not None else _del_calendari(cfg, c)
    f = dict(k.get('fitxa') or {})
    f.update(c.get('fitxa') or {})
    f.update(load(os.path.join(DADES, c['id'], 'fitxa.json'), {}) if c.get('id') else {})   # la que treu la torre de la normativa
    lloc = c.get('lloc') or k.get('lloc')
    if lloc and f.get('installacio') and f['installacio'].lower() not in lloc.lower():
        lloc = f"{lloc} · {f['installacio']}"
    if lloc and lloc != 'per determinar':
        f['lloc'] = lloc
    elif not f.get('lloc'):
        f['lloc'] = 'Per determinar'
    pis = c.get('piscina') or k.get('piscina') or f.get('piscina')
    if pis:
        f['piscina'] = pis
    return f or None


def index(cfg):
    """dades/competicions.json: la llista que ensenya el selector de la pàgina (la més recent primer)."""
    try:                                           # v34: claus dels enllaços d'una sola competició
        import acces
        acces.publica(cfg, DADES)
    except Exception as e:
        print('  ! accés', e)
    llista = []
    for c in cfg['competicions']:
        r = load(os.path.join(DADES, c['id'], 'resultats.json'), None)
        llista.append({'id': c['id'], 'nom': c.get('nom') or (r or {}).get('meet', {}).get('name', c['id']),
                       'lloc': c.get('lloc') or (r or {}).get('meet', {}).get('place', ''),
                       'inici': c.get('inici', ''), 'fi': c.get('fi') or c.get('inici', ''), 'activa': es_activa(c),
                       'updated': (r or {}).get('updated'), 'proves': len((r or {}).get('events', [])),
                       'medalles': c.get('medalles'), 'nota': c.get('nota'),
                       'enllacos': (c.get('enllacos') or []) + load(os.path.join(DADES, c['id'], 'enllacos.json'), []),
                       'fitxa': _fitxa(cfg, c)})
    # v11: les competicions del calendari del club que encara no són a config.json (sense resultats en línia)
    for k in cfg.get('calendari', []):
        ini, fi = k.get('inici', ''), k.get('fi') or k.get('inici', '')
        if not ini or any(_del_calendari(cfg, c) is k for c in cfg['competicions']):   # v31b: ja hi és com a competició
            continue
        llista.append({'id': 'cal-' + ini + '-' + re.sub(r'[^a-z0-9]+', '-', unicodedata.normalize('NFKD', k.get('nom', '').lower()).encode('ascii', 'ignore').decode())[:30].strip('-'), 'nom': k.get('nom', ''),
                       'lloc': k.get('lloc', ''), 'inici': ini, 'fi': fi, 'activa': False, 'pendent': True,
                       'nota': k.get('nota'), 'enllacos': k.get('enllacos', []), 'fitxa': _fitxa(cfg, {}, k)})
    llista.sort(key=lambda c: c['inici'], reverse=True)
    save(os.path.join(DADES, 'competicions.json'), {'club': cfg['club'], 'competicions': llista})


def es_activa(c, avui=None):
    """"activa": true / false, o "auto" (per defecte): del dia abans de l'inici al dia després del final."""
    a = c.get('activa', 'auto')
    if a != 'auto':
        return bool(a)
    if c.get('id') and os.path.exists(os.path.join(DADES, c['id'], 'acabada.json')):
        return False                                   # v38: ja tenim els resultats complets
    if c.get('inici') and (avui or dt.date.today()) > dt.date.fromisoformat(c.get('fi') or c['inici']):
        r = load(os.path.join(DADES, c.get('id', '-'), 'resultats.json'), {})
        evs = r.get('events') or []
        if evs and all(e.get('results') for e in evs):
            return False                               # v38: l'endemà, si totes les proves ja tenen resultats
    if not c.get('inici'):
        return False
    avui = avui or dt.date.today()
    ini = dt.date.fromisoformat(c['inici'])
    fi = dt.date.fromisoformat(c.get('fi') or c['inici'])
    return ini - dt.timedelta(days=1) <= avui <= fi + dt.timedelta(days=1)


def push():
    subprocess.run(['git', 'add', 'dades'], check=True)
    if subprocess.run(['git', 'diff', '--cached', '--quiet']).returncode:
        subprocess.run(['git', 'commit', '-q', '-m', 'Resultats actualitzats'], check=True)
        subprocess.run(['git', 'pull', '-q', '--rebase'], check=True)
        subprocess.run(['git', 'push', '-q'], check=True)
        print('↑ publicat')


def properes(cfg, actives_ids):
    """v19: les competicions de les properes setmanes es tornen a llegir soles cada 15 min (i si swimrankings
    canvia de carpeta, es canvia sol). Retorna True si hi ha hagut canvis."""
    fet, html = False, {}
    for c in cfg['competicions']:
        if c['id'] in actives_ids or not (c.get('url_base') or c.get('pagina') or c.get('fitxers') or c.get('fcn')) or not fonts.finestra(c):
            continue
        cami = os.path.join(DADES, c['id'], 'estat.json')
        est = load(cami, {})
        nova = fonts.revisa_swimrankings(c, est, html)
        if not (nova or fonts.toca_propera(c)):
            continue
        print('· (propera)', c['id'])
        try:
            canvi = passada(c, est, 0, cfg['club'])
        except Exception as e:
            print('  !', c['id'], type(e).__name__, e)
            canvi = 0
        if canvi or nova:
            desa_resultats(c, cfg['club'])
            fet = True
        save(cami, est)
        if telegram:                                     # v24: missatge previ al canal (2 dies abans)
            try:
                telegram.revisa(c, load(os.path.join(DADES, c['id'], 'resultats.json'), {}), cfg['club'])
            except Exception as e:
                print('  ! telegram', e)
    return fet


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--minuts', type=float, default=0, help='repetir durant aquests minuts')
    ap.add_argument('--push', action='store_true', help='fer commit i push si hi ha canvis')
    ap.add_argument('--comp', action='append', default=[], help='v10: baixar ara aquesta competició encara que no sigui activa (p. ex. una de passada)')
    a = ap.parse_args()

    cfg = load(os.path.join(ROOT, 'config.json'), None)
    for c in cfg['competicions']:
        fonts.aplica(c)
    try:                                           # v26: convocatòries de la FCN trobades soles
        import fcn_descobreix
        fcn_descobreix.competicions_descobertes(cfg)
    except Exception as e:
        print('  ! fcn descobertes', e)
    try:                                           # v27: competicions de la RFEN trobades soles
        import rfen_descobreix
        rfen_descobreix.competicions_descobertes(cfg)
    except Exception as e:
        print('  ! rfen descobertes', e)
    if not a.comp:                                 # v43: correus de la FCN (natacio@natacio.cat) → revisar al moment
        try:
            import correus_fcn
            if correus_fcn.revisa(cfg, index) and a.push:
                push()
        except Exception as e:
            print('  ! correus fcn', e)
    actives = [c for c in cfg['competicions'] if (c['id'] in a.comp if a.comp else es_activa(c))]
    if a.comp and not actives:
        print('No trobo', a.comp, 'a config.json')
    index(cfg)
    try:                                           # v14: rànquings d'accés en PDF (DS de Reis…)
        import ranquing
        if ranquing.actualitza(cfg) and not a.comp and not actives and a.push:
            push()
    except Exception as e:
        print('  ! rànquing', e)
    try:                                           # v18: avisos a la App CNN amb els rànquings definitius
        import avisos_ranquing
        avisos_ranquing.revisa(cfg)
    except Exception as e:
        print('  ! avisos rànquing', e)
    try:                                           # v23: resultats del club → Temps › RESULTATS (amb revisió)
        import resultats_temps
        resultats_temps.revisa(cfg)
    except Exception as e:
        print('  ! resultats → Temps', e)
    if not a.comp:                                 # v25: fotos del Jaime al bot → carrusel d'Instagram
        try:
            import carrusel
            carrusel.revisa()
        except Exception as e:
            print('  ! carrusel', e)
    if not a.comp:
        try:
            if properes(cfg, {c['id'] for c in actives}):
                index(cfg)
        except Exception as e:
            print('  ! properes', e)
    if not actives and not a.comp:                 # v26: cerca de convocatòries noves (2 cops al dia, mai en directe)
        try:
            import fcn_descobreix
            if fcn_descobreix.cerca(cfg):
                fcn_descobreix.competicions_descobertes(cfg)
                index(cfg)
        except Exception as e:
            print('  ! fcn descobreix', e)
        try:                                       # v27: normatives i pàgines noves de la RFEN
            import rfen_descobreix
            if rfen_descobreix.revisa(cfg):
                rfen_descobreix.competicions_descobertes(cfg)
                index(cfg)
        except Exception as e:
            print('  ! rfen descobreix', e)
        try:                                       # v29: fitxa de les competicions de la FCN (de la normativa)
            import fitxa_fcn
            if fitxa_fcn.revisa(cfg):
                index(cfg)
        except Exception as e:
            print('  ! fitxa fcn', e)
    try:                                           # v32: ordre dels relleus indicat pel club
        import relleus
        relleus.revisa(cfg, 0)
    except Exception as e:
        print('  ! relleus', e)
    if not actives:
        print('Cap competició activa a config.json')
        if a.push:
            push()
        return
    estats = {c['id']: load(os.path.join(DADES, c['id'], 'estat.json'), {}) for c in actives}
    if a.push:                                     # v31d: publica ja la llista i les fitxes (abans només es publicava si canviaven els resultats)
        try:
            push()
        except Exception as e:
            print('  ! push inicial', e)
    fi, ronda = time.time() + a.minuts * 60, 0
    nou_mmp = False
    if marques:                                    # v13: marques de Temps (com a molt un cop per hora)
        marques.baixa()
        try:
            tm = os.path.getmtime(marques.FITXER)
            for c in actives:
                f = os.path.join(DADES, c['id'], 'resultats.json')
                if os.path.exists(f) and os.path.getmtime(f) < tm:
                    desa_resultats(c, cfg['club'])
                    nou_mmp = True
        except OSError:
            pass
    while True:
        hi_ha, nou_mmp = nou_mmp, False
        for c in actives:
            print('·', c['id'])
            nova = False
            try:
                nova = fonts.revisa_swimrankings(c, estats[c['id']], {})
            except Exception as e:
                print('  ! swimrankings', e)
            if passada(c, estats[c['id']], ronda, cfg['club']) or nova:
                desa_resultats(c, cfg['club'])
                save(os.path.join(DADES, c['id'], 'estat.json'), estats[c['id']])
                hi_ha = True
            if telegram and not a.comp and es_activa(c):          # v12: només en directe, mai amb --comp
                try:
                    telegram.revisa(c, load(os.path.join(DADES, c['id'], 'resultats.json'), {}), cfg['club'])
                except Exception as e:
                    print('  ! telegram', e)
        if not a.comp:
            try:
                import carrusel
                carrusel.revisa()
            except Exception as e:
                print('  ! carrusel', e)
        if not a.comp and ronda and ronda % 10 == 0:      # v19: també les properes mentre hi ha una competició en directe
            try:
                hi_ha = properes(cfg, {c['id'] for c in actives}) or hi_ha
            except Exception as e:
                print('  ! properes', e)
        try:                                       # v32: ordre dels relleus (com a molt cada 2 minuts)
            import relleus
            hi_ha = relleus.revisa(cfg) or hi_ha
        except Exception as e:
            print('  ! relleus', e)
        if hi_ha:
            index(cfg)
            if a.push:
                push()
        ronda += 1
        if time.time() + int(os.environ.get('CADA_SEGONS', cfg.get('cada_segons', 120))) > fi:
            break
        time.sleep(int(os.environ.get('CADA_SEGONS', cfg.get('cada_segons', 120))))


if __name__ == '__main__':
    main()
