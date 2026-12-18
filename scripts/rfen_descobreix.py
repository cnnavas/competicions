#!/usr/bin/env python3
"""v27 · La torre vigila sola la web de la RFEN (com fa amb la FCN a fcn_descobreix.py).

Dues vegades al dia:
  1. Normatives: llegeix rfen.es › Normativas natación <temporada>. Si hi ha un PDF nou (normativa nova o
     actualitzada), avisa el Jaime i els tècnics (Telegram + App CNN). Mai els nedadors.
  2. Calendari: per a cada competició del calendari del club que porta "rfen": {"codi": "27-401"} a config.json,
     busca al calendari de la RFEN la seva pàgina (pel codi) i, dins la pàgina, la carpeta de resultats de
     campeonatos.rfen.es. Quan la troba, avisa l'equip tècnic i la competició entra sola al visor, amb resultats i llistes de sortida com l'Open P25.

Només dades públiques. Res de dades de nedadors.

Prova a mà:
    python3 scripts/rfen_descobreix.py --normatives     → llista les normatives que veu ara
    python3 scripts/rfen_descobreix.py --calendari 2027 3 → esdeveniments de natació d'aquest mes (amb codi)
    python3 scripts/rfen_descobreix.py --ara            → fa la revisió completa ara
"""
import datetime as dt
import html as H
import json
import os
import re
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DADES = os.path.join(ROOT, 'dades')
DESC = os.path.join(DADES, 'rfen-descobertes.json')
ESTAT = os.path.join(os.path.dirname(ROOT), '.cnn-rfen.json')
UA = 'Mozilla/5.0 (X11; Linux i686) CN-Navas-resultats/1.0 (+https://cnnavas.github.io/competicions)'
WEB = 'https://rfen.es/especialidades/natacion/'
CADA = 12 * 3600


def _load(p, d):
    try:
        return json.load(open(p, encoding='utf-8'))
    except Exception:
        return d


def _save(p, d):
    tmp = p + '.tmp'
    json.dump(d, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def _get(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Language': 'es,ca;q=0.8'})
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read().decode('utf-8', 'replace')


def _text(s):
    return re.sub(r'\s+', ' ', H.unescape(re.sub(r'<[^>]+>', ' ', s or ''))).strip()


def temporada(d=None):
    d = d or dt.date.today()
    a = d.year if d.month >= 9 else d.year - 1
    return f'{a % 100:02d}-{(a + 1) % 100:02d}'


def normatives(temp=None):
    """[(etiqueta, url_pdf)] de la pàgina de normatives de la temporada."""
    h = _get(f'{WEB}section/normativas-natacion-{temp or temporada()}')
    out, vist = [], set()
    for href, txt in re.findall(r'<a[^>]+href="(https?://cdn\.rfen\.es/sectionFiles/[^"]+\.pdf)"[^>]*>(.*?)</a>', h, re.S | re.I):
        if href in vist:
            continue
        vist.add(href)
        out.append((_text(txt) or href.rsplit('/', 1)[-1], href))
    return out


def calendari(any_, mes):
    """[(text, url_section)] dels esdeveniments del mes. La web compta els mesos des de 0 (11 = desembre),
    així que es demanen els dos possibles i es treuen els repetits."""
    out, vist = [], set()
    for m in (mes - 1, mes):
        try:
            h = _get(f'{WEB}calendario/?_year={any_}&_month={m}&_view=list')
        except Exception as e:
            print('  ! calendari rfen', any_, m, e)
            continue
        for href, txt in re.findall(r'<a[^>]+href="(https?://rfen\.es/especialidades/natacion/section/[^"]+)"[^>]*>(.*?)</a>', h, re.S | re.I):
            t = _text(txt)
            if href in vist or not re.search(r'\(\d{2}-\d{3}\)', t):
                continue
            vist.add(href)
            out.append((t, href))
    return out


def carpeta(section):
    """Carpeta de campeonatos.rfen.es (resultats, sortides) que surt a la pàgina de la competició."""
    m = re.search(r'https?://campeonatos\.rfen\.es/\d{2}-\d{2}/[A-Za-z0-9_\-]+/', _get(section))
    return m.group(0) if m else None


def _avisa(text, titol):
    try:
        import fcn_descobreix
        fcn_descobreix._avisa(text, titol)
    except Exception as e:
        print('  ! avís', e)


def revisa(cfg, forca=False):
    e = _load(ESTAT, {})
    if not forca and time.time() - e.get('ultim', 0) < CADA:
        return False
    primera = 'pdfs' not in e
    desc = _load(DESC, {'competicions': {}})
    canvis = False

    # 1 · normatives noves
    try:
        pdfs = normatives()
        noves = [(t, u) for t, u in pdfs if u not in e.get('pdfs', [])]
        e['pdfs'] = sorted(set(e.get('pdfs', [])) | {u for _, u in pdfs})
        if not primera:
            for t, u in noves:
                print('  📄 normativa RFEN nova:', t)
                _avisa(f'📄 Nova normativa de la RFEN: {t}\n{u}', '📄 Nova normativa RFEN')
    except Exception as ex:
        print('  ! normatives rfen', ex)

    # 2 · pàgina i carpeta de resultats de les competicions RFEN del calendari del club
    avui = dt.date.today()
    for k in cfg.get('calendari', []):
        codi = (k.get('rfen') or {}).get('codi')
        if not codi or dt.date.fromisoformat(k.get('fi') or k['inici']) < avui - dt.timedelta(days=3):
            continue
        x = desc['competicions'].setdefault(codi, {'nom': k['nom']})
        try:
            if not x.get('section'):
                ini = dt.date.fromisoformat(k['inici'])
                for t, u in calendari(ini.year, ini.month):
                    if f'({codi})' in t:
                        x.update(section=u, nom_rfen=t)
                        canvis = True
                        print('  ✓ RFEN', codi, u)
                        _avisa(f"🗓️ La RFEN ja té la pàgina de {k['nom']}:\n{u}", '🗓️ Competició RFEN')
                        break
            if x.get('section') and not x.get('url_base'):
                c = carpeta(x['section'])
                if c:
                    x['url_base'] = c
                    canvis = True
                    print('  ✓ RFEN resultats', codi, c)
                    _avisa(f"📊 {k['nom']}: la torre ja segueix les llistes i els resultats.\n{c}", '📊 Competició RFEN al visor')
        except Exception as ex:
            print('  ! rfen', codi, ex)

    e['ultim'] = time.time()
    _save(ESTAT, e)
    if canvis:
        _save(DESC, desc)
    return canvis


def competicions_descobertes(cfg):
    """Les competicions RFEN del calendari del club que ja tenen carpeta de resultats entren al visor."""
    desc = _load(DESC, {'competicions': {}})['competicions']
    bases = {c.get('url_base') for c in cfg.get('competicions', [])}
    for k in cfg.get('calendari', []):
        x = desc.get((k.get('rfen') or {}).get('codi') or '-')
        if not x or not x.get('url_base') or x['url_base'] in bases:
            continue
        cfg['competicions'].append({'id': 'rfen-' + (k['rfen']['codi']), 'nom': k['nom'], 'lloc': k.get('lloc', ''),
                                    'inici': k['inici'], 'fi': k.get('fi') or k['inici'], 'piscina': k.get('piscina'),
                                    'url_base': x['url_base'], 'activa': 'auto', 'medalles': 'per_any',
                                    'nota': 'Competició de la RFEN (trobada automàticament)'})


if __name__ == '__main__':
    cfg = _load(os.path.join(ROOT, 'config.json'), {})
    a = sys.argv[1:]
    if a[:1] == ['--normatives']:
        for t, u in normatives():
            print('-', t, '\n   ', u)
    elif a[:1] == ['--calendari'] and len(a) == 3:
        for t, u in calendari(int(a[1]), int(a[2])):
            print('-', t, '\n   ', u)
    elif a[:1] == ['--ara']:
        print('Canvis:', revisa(cfg, forca=True))
        print(json.dumps(_load(DESC, {}), ensure_ascii=False, indent=1))
    else:
        print(__doc__)
