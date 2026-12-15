#!/usr/bin/env python3
"""v15 · Escuts de tots els clubs d'Espanya (pàgina de clubs de la RFEN, plataforma Leverade).

Llegeix https://wp.rfen.es/es/clubs (1382 clubs, en pàgines), baixa l'escut de cada club que en té
(miniatura 90×90) a escuts/rfen/ i afegeix a dades/escuts.json una taula «_nucli»: nom net del club → imatge.
El «nom net» treu les sigles (CN, CE, UE, Club Natació…) i ordena les paraules, perquè
«NAVÀS, CN», «C.N. Navas» i «Club Natació Navàs» donin el mateix: «navas».

Ús (pestanya de la torre):
    python3 scripts/escuts.py --prova    → només llegeix la 1a pàgina i diu què troba (no baixa res)
    python3 scripts/escuts.py            → ho fa tot (uns minuts la primera vegada; després només els nous)
"""
import html
import http.cookiejar
import json
import os
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CARPETA = os.path.join(ROOT, 'escuts', 'rfen')
FITXER = os.path.join(ROOT, 'dades', 'escuts.json')
BASE = 'https://wp.rfen.es/es/'
UA = 'Mozilla/5.0 (X11; Linux) CN Navas visor'
GENERIQUES = set('c n cn ce cen cd cp ue ae ge se an club natacio natacion nat natat natacion esportiu esportiva deportivo deportiva '
                 'centre centro de del la el l d s a i y aquatic aquatico aquatica ass esp fed unio union grup gr nau esports deportes '
                 'societat sociedad agrupacio agrupacion asociacion associacio'.split())


def nucli(nom):
    """Nom net del club, igual que la funció nucli() del visor."""
    t = unicodedata.normalize('NFKD', str(nom or '')).encode('ascii', 'ignore').decode().lower()
    t = re.sub(r'\s+\d+$', '', t)
    paraules = [w for w in re.findall(r'[a-z0-9]+', t) if w not in GENERIQUES and len(w) > 1]
    return ''.join(sorted(paraules))


class Web:
    def __init__(self):
        self.cj = http.cookiejar.CookieJar()
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cj))
        self.op.addheaders = [('User-Agent', UA), ('Accept-Language', 'es')]

    def get(self, url, ajax=False, referer=None):
        req = urllib.request.Request(url)
        if ajax:
            req.add_header('X-Requested-With', 'XMLHttpRequest')
            req.add_header('Accept', 'application/json, text/javascript, */*; q=0.01')
        if referer:
            req.add_header('Referer', referer)
        with self.op.open(req, timeout=60) as r:
            return r.read()


def files(txt):
    """[(nom, delegació, url_escut)] d'un tros d'HTML (o d'una resposta JSON que el porta dins)."""
    if txt.lstrip().startswith('{') or txt.lstrip().startswith('['):
        try:
            d = json.loads(txt)
            txt = json.dumps(d, ensure_ascii=False).replace('\\/', '/').replace('\\"', '"').replace('\\n', '\n').replace('\\t', ' ')
        except Exception:
            pass
    out = []
    for tr in re.findall(r'<tr>(.*?)</tr>', txt, re.S):
        img = re.search(r'colstyle-emblema.*?<img[^>]*src="([^"]+)"', tr, re.S)
        nom = re.search(r'colstyle-nombre">\s*(.*?)\s*</td>', tr, re.S)
        dele = re.search(r'colstyle-delegacion">\s*(.*?)\s*</td>', tr, re.S)
        if nom:
            out.append((html.unescape(re.sub(r'<[^>]+>', '', nom[1])).strip(), html.unescape(dele[1]).strip() if dele else '', img[1] if img else ''))
    return out


def llista_clubs(prova=False):
    w = Web()
    pag = w.get(BASE + 'clubs').decode('utf-8', 'replace')
    primera = files(pag)
    sec = dict(re.findall(r'<input type="hidden" name="(type|id|rows|data)" value="([^"]*)"', pag.split('ml-secondary-inputs', 1)[-1][:3000]))
    total = re.search(r'de (\d+) <a class="ml-trigger"', pag)
    print(f'  1a pàgina: {len(primera)} clubs · pàgines: {total[1] if total else "?"} · camps: {sorted(sec)}')
    if prova:
        for f in primera[:5]:
            print('   ', f)
    clubs = list(primera)
    # demanem 500 per pàgina (com el desplegable «Mostrar 500» de la pàgina)
    q = dict(sec, select='500')
    try:
        r = w.get(BASE + 'ajax/table-set-max-rows?' + urllib.parse.urlencode(q), ajax=True, referer=BASE + 'clubs').decode('utf-8', 'replace')
    except Exception as e:
        print('  ! no puc canviar a 500 per pàgina:', e)
        return clubs
    f500 = files(r)
    print(f'  amb 500 per pàgina: {len(f500)} clubs a la 1a pàgina')
    if prova:
        print('  (resposta, primers 300 caràcters):', r[:300].replace('\n', ' '))
        return clubs + f500
    if not f500:
        return clubs
    clubs = f500
    sec['rows'] = '500'
    try:                                  # la resposta porta els camps nous (p. ex. un «data» diferent)
        cont = json.loads(r).get('content', '')
        sec.update(dict(re.findall(r'<input type="hidden" name="(type|id|rows|data)" value="([^"]*)"', cont.split('ml-secondary-inputs', 1)[-1][:3000])))
    except Exception:
        pass
    for n in range(2, 6):
        try:
            r = w.get(BASE + 'ajax/table-page?' + urllib.parse.urlencode(dict(sec, input=str(n), actual=str(n - 1))), ajax=True, referer=BASE + 'clubs').decode('utf-8', 'replace')
        except Exception as e:
            print('  ! pàgina', n, e)
            break
        fs = files(r)
        nous = [f for f in fs if f not in clubs]
        print(f'  pàgina {n}: {len(fs)} clubs ({len(nous)} nous)')
        if not nous:
            break
        clubs += nous
        time.sleep(1)
    return clubs


def main(prova=False):
    clubs = llista_clubs(prova)
    if prova:
        return
    amb = [c for c in clubs if c[2] and 'defaults/' not in c[2]]
    print(f'  {len(clubs)} clubs, {len(amb)} amb escut')
    os.makedirs(CARPETA, exist_ok=True)
    try:
        esc = json.load(open(FITXER, encoding='utf-8'))
    except Exception:
        esc = {}
    taula = esc.get('_nucli', {})
    w, nous = Web(), 0
    # primer els de Catalunya: si dos clubs d'Espanya tenen el mateix nom net, mana el català
    for nom, dele, url in sorted(amb, key=lambda c: (not c[1].startswith('Catalunya'), c[0])):
        k = nucli(nom)
        if not k or (k in taula and not dele.startswith('Catalunya')):
            continue
        fitxer = os.path.join(CARPETA, k[:60] + '.jpg')
        rel = os.path.relpath(fitxer, ROOT).replace(os.sep, '/')
        if not os.path.exists(fitxer):
            dades = None
            for u in (url.replace('.30x30.', '.90x90.'), url):
                try:
                    dades = w.get(u)
                    break
                except Exception:
                    continue
            if not dades:
                continue
            open(fitxer, 'wb').write(dades)
            nous += 1
            time.sleep(0.2)
        taula[k] = rel
    esc['_nucli'] = taula
    json.dump(esc, open(FITXER, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print(f'  escuts: {len(taula)} a la taula · {nous} baixats ara · navas → {taula.get("navas", "—")}')


if __name__ == '__main__':
    main(prova='--prova' in sys.argv)
