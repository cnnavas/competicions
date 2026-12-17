#!/usr/bin/env python3
"""v19 · Que les competicions s'actualitzin soles, sense haver de forçar res.

1) Competicions properes (fins a PROPERES_DIES abans de l'inici): la torre en torna a llegir les llistes
   (inscrits, sortides, resultats) cada PROPERES_CADA segons, encara que no estiguin «actives».
2) live.swimrankings.net: si l'organitzador torna a pujar la competició amb un número nou
   (p. ex. 12090 → 12145), la torre ho detecta a la portada de live.swimrankings.net (pel nom, el lloc i la data)
   i canvia sola a la carpeta nova. Ho desa a dades/<id>/font.json (config.json no es toca).
   Si després poses a mà una altra adreça a config.json, mana la de config.json.

Prova a mà:  python3 scripts/fonts.py trofeu-nadal-2026   → diu quina carpeta de swimrankings trobaria
"""
import datetime as dt
import html as htmlmod
import json
import os
import re
import shutil
import sys
import time
import unicodedata
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DADES = os.path.join(ROOT, 'dades')
UA = 'CN-Navas-resultats/1.0 (+https://cnnavas.github.io/competicions)'
PROPERES_DIES = 21          # comença a mirar 3 setmanes abans
PROPERES_CADA = 15 * 60     # cada 15 minuts
SR_CADA = 30 * 60           # la portada de swimrankings, cada 30 minuts (cada 10 el dia de la competició)
SR = 'live.swimrankings.net'
GENERIQUES = {'de', 'del', 'la', 'el', 'les', 'els', 'i', 'y', 'the', 'of', 'per', 'a'}
TEMPS = os.path.join(os.path.dirname(ROOT), '.cnn-fonts-temps.json')   # rellotges (fora del repositori)


def _sa(s):
    return unicodedata.normalize('NFKD', str(s or '')).encode('ascii', 'ignore').decode().lower()


def _paraules(s):
    return [w for w in re.findall(r'[a-z0-9]+', _sa(s)) if w not in GENERIQUES]


def _load(p, d):
    try:
        return json.load(open(p, encoding='utf-8'))
    except Exception:
        return d


def _save(p, d):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + '.tmp'
    json.dump(d, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def aplica(c):
    """Si la torre ha trobat una carpeta nova de swimrankings, la fa servir (només si config.json no ha canviat)."""
    f = _load(os.path.join(DADES, c['id'], 'font.json'), None)
    if f and f.get('url_base') and (c.get('url_base') or '').rstrip('/') == (f.get('de') or '').rstrip('/'):
        c['url_base'] = f['url_base']
    return c


def finestra(c, avui=None):
    """True si falten com a molt PROPERES_DIES per començar i encara no ha acabat."""
    if not c.get('inici'):
        return False
    avui = avui or dt.date.today()
    ini = dt.date.fromisoformat(c['inici'])
    fi = dt.date.fromisoformat(c.get('fi') or c['inici'])
    return ini - dt.timedelta(days=PROPERES_DIES) <= avui <= fi + dt.timedelta(days=1)


def _rellotge(cid, k, cada):
    """True (i apunta l'hora) si fa més de «cada» segons que no es fa la feina k d'aquesta competició."""
    t = _load(TEMPS, {})
    if time.time() - t.get(f'{cid}|{k}', 0) < cada:
        return False
    t[f'{cid}|{k}'] = time.time()
    _save(TEMPS, t)
    return True


def toca_propera(c):
    return _rellotge(c['id'], 'properes', PROPERES_CADA)


def _id(u):
    m = re.search(re.escape(SR) + r'/(\d+)', u or '')
    return int(m[1]) if m else None


def candidats(html, c):
    """Les reunions de la portada de swimrankings que s'assemblen a aquesta competició: [(id, text)]."""
    nom = _paraules(c.get('nom'))
    lloc = _paraules(c.get('lloc'))
    ini = dt.date.fromisoformat(c['inici']) if c.get('inici') else None
    out = []
    for tros in re.split(r'<tr[\s>]', html, flags=re.I)[1:]:
        ids = {int(x) for x in re.findall(r'href="[^"]*?/(\d{4,7})/?"', tros)}
        if len(ids) != 1:
            continue
        text = re.sub(r'<[^>]+>', ' ', tros.split('</tr>')[0])
        text = htmlmod.unescape(text).replace('\xa0', ' ')
        p = set(re.findall(r'[a-z0-9]+', _sa(text)))
        if not nom or sum(w in p for w in nom) < max(2, round(len(nom) * 0.8)):
            continue
        if lloc and not any(w in p for w in lloc):
            continue
        if ini and str(ini.year) not in p:                # l'any ha de coincidir (per no agafar l'edició passada)
            continue
        out.append((ids.pop(), ' '.join(text.split())[:120]))
    return out


def portada():
    req = urllib.request.Request(f'https://{SR}/', headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read().decode('utf-8', 'replace')


def revisa_swimrankings(c, estat, html_cache):
    """Busca si la competició s'ha tornat a pujar amb un número nou. Retorna True si ha canviat de carpeta."""
    actual = _id(c.get('url_base'))
    if not actual:
        return False
    cada = 10 * 60 if c.get('inici') and dt.date.fromisoformat(c['inici']) <= dt.date.today() else SR_CADA
    if not _rellotge(c['id'], 'sr', cada):
        return False
    try:
        if 'html' not in html_cache:
            html_cache['html'] = portada()
        cands = candidats(html_cache['html'], c)
    except Exception as e:
        print('  ! swimrankings', type(e).__name__, e)
        return False
    nou = max((i for i, _ in cands), default=None)
    if not nou or nou <= actual:
        return False
    base = f'https://{SR}/{nou}/'
    try:                                                  # comprova que la carpeta nova existeix
        urllib.request.urlopen(urllib.request.Request(base, headers={'User-Agent': UA}), timeout=30).read(200)
    except Exception as e:
        print('  ! swimrankings', base, e)
        return False
    cfg_url = _load(os.path.join(ROOT, 'config.json'), {})
    de = next((x.get('url_base') for x in cfg_url.get('competicions', []) if x['id'] == c['id']), c.get('url_base'))
    _save(os.path.join(DADES, c['id'], 'font.json'), {'de': de, 'url_base': base, 'trobat': dt.datetime.now().isoformat(timespec='minutes')})
    print(f"  ★ {c['id']}: la competició s'ha tornat a pujar a swimrankings → {base}")
    shutil.rmtree(os.path.join(DADES, c['id'], 'parts'), ignore_errors=True)   # les llistes velles ja no valen
    estat.clear()
    c['url_base'] = base
    return True


if __name__ == '__main__':
    cfg = _load(os.path.join(ROOT, 'config.json'), {})
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    c = next((x for x in cfg.get('competicions', []) if x['id'] == sys.argv[1]), None)
    if not c:
        sys.exit('No trobo ' + sys.argv[1] + ' a config.json')
    aplica(c)
    print('Ara llegeix de:', c.get('url_base'))
    print('Llegeix sola:', 'sí' if finestra(c) else 'encara no (més de %d dies)' % PROPERES_DIES)
    for i, t in candidats(portada(), c):
        print(f'  {i}: {t}')
